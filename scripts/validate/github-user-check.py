# -*- coding: utf-8 -*-
"""
This is a validation script to make sure that pending pull requests have been
submitted by a valid user. This script is mostly informed by the Yaml file in
the same folder: github-user-list.yml.
"""

import os.path
import sys
import time
import yaml
import subprocess
import requests
import fnmatch

# We only need to protect certain folders that contain data and/or metadata.
PROTECTED_FOLDERS = ['data/', 'meta/']

# Hardcoded repo information.
# Prefer the repo CircleCI is actually building, so forks/renames still work.
GITHUB_ORG = os.environ.get('CIRCLE_PROJECT_USERNAME', 'armstat')
GITHUB_REPO = os.environ.get('CIRCLE_PROJECT_REPONAME', 'sdg-data-armenia')

print('Checking user permissions...')

# Get the github-user-list.yml file data.
file_path = os.path.join('scripts', 'validate', 'github-user-list.yml')
with open(file_path, 'r') as stream:
    try:
        users = yaml.load(stream, Loader=yaml.FullLoader)
    except yaml.YAMLError as e:
        print(e)
        sys.exit(1)

# Get the files changed in the commits.
cmd = ['git', 'diff-tree', '--name-only', '-r', 'HEAD']
proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

# Loop through the lines of output that the above Git command produced.
for index, line in enumerate(proc.stdout.readlines()):
  change = line.decode('utf-8').strip()
  if index == 0:
    # The first line is the commit ID, which we use to get the Github user.
    github_api_request = "https://api.github.com/repos/%s/%s/commits/%s" \
      % (GITHUB_ORG, GITHUB_REPO, change)
    headers = {'Accept': 'application/vnd.github+json'}
    # Unauthenticated API calls are limited to 60/hour per IP, which shared CI
    # runners exhaust quickly. Set GITHUB_TOKEN in the CI project to avoid it.
    github_token = os.environ.get('GITHUB_TOKEN')
    if github_token:
      headers['Authorization'] = 'Bearer %s' % github_token
      print('-- Using authenticated GitHub API request (GITHUB_TOKEN is set).')
    else:
      print('-- WARNING: GITHUB_TOKEN is not set; using unauthenticated GitHub API '
            '(likely to be throttled on CI).')
    # Retry briefly on throttling (429/403), honouring Retry-After up to 60s.
    max_attempts = 4
    for attempt in range(1, max_attempts + 1):
      try:
        http_response = requests.get(github_api_request, headers=headers, timeout=30)
        response = http_response.json()
      except (requests.exceptions.RequestException, ValueError) as e:
        print(e)
        sys.exit(1)
      if http_response.status_code not in (403, 429) or attempt == max_attempts:
        break
      retry_after = http_response.headers.get('Retry-After', '')
      wait = min(int(retry_after), 60) if retry_after.isdigit() else 15 * attempt
      print("GitHub API throttled (HTTP %s), retrying in %ss (attempt %s/%s)..."
            % (http_response.status_code, wait, attempt, max_attempts))
      time.sleep(wait)

    if http_response.status_code != 200:
      print("GitHub API request failed (HTTP %s) for %s: %s"
            % (http_response.status_code, github_api_request,
               response.get('message', response) if isinstance(response, dict) else response))
      sys.exit(1)

    # The author is null when the commit email is not linked to a GitHub account.
    author = response.get('author')
    if not author or 'login' not in author:
      commit_author = response.get('commit', {}).get('author', {})
      print("Commit %s has no linked GitHub user (author email: %s). "
            "Add that email to the GitHub account that made the commit."
            % (change, commit_author.get('email')))
      sys.exit(1)

    # Exit now if the author is an administrator.
    user = author['login']
    if user in users and 'administrator' == users[user]:
      print("-- User '%s' is an administrator: skipping Github user check." % user)
      sys.exit(0)

  else:
    # The rest of the lines of output are files that were changed.
    # We only care about certain folders, so skip all others.
    is_protected_folder = False
    for protected_folder in PROTECTED_FOLDERS:
      if change.startswith(protected_folder):
        is_protected_folder = True

    # Test the changed files against the allowed indicators for the user.
    if is_protected_folder:
      indicator_listed = user in users and 'indicators' in users[user]
      indicator_matched = False
      if indicator_listed:
        for indicator in users[user]['indicators']:
          if fnmatch.fnmatch(change, '*' + indicator + '*'):
            indicator_matched = True

      if not indicator_listed or not indicator_matched:
        raise RuntimeError("Changed file '%s' is not in list of allowed indicators for user '%s'." % (change, user))

    # If still here, give feedback.
    print("-- change permitted: %s" % change)

# No exceptions, so we report success.
print('Success')
