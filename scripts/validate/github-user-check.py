# -*- coding: utf-8 -*-
"""
This is a validation script to make sure that pending pull requests have been
submitted by a valid user. This script is mostly informed by the Yaml file in
the same folder: github-user-list.yml.
"""

import os.path
import sys
import yaml
import subprocess
import fnmatch

# We only need to protect certain folders that contain data and/or metadata.
PROTECTED_FOLDERS = ['data/', 'meta/']

print('Checking user permissions...')

# Get the github-user-list.yml file data.
file_path = os.path.join('scripts', 'validate', 'github-user-list.yml')
with open(file_path, 'r') as stream:
    try:
        users = yaml.load(stream, Loader=yaml.FullLoader)
    except yaml.YAMLError as e:
        print(e)
        sys.exit(1)

# GitHub usernames are case-insensitive, so look them up that way.
users = {str(name).lower(): value for name, value in users.items()}

# The user who triggered this pipeline, as authenticated by GitHub/CircleCI.
# This avoids the GitHub API (which throttles CI runners) and, unlike the
# commit author, cannot be spoofed by setting a different git email.
user = os.environ.get('CIRCLE_USERNAME', '').strip()
if not user:
  print("CIRCLE_USERNAME is not set: the user who triggered this pipeline "
        "has no CircleCI account linked. They need to log in to CircleCI "
        "with GitHub once, then the pipeline can be re-run.")
  sys.exit(1)
user_key = user.lower()
print("-- Pipeline triggered by GitHub user '%s'." % user)

# Exit now if the user is an administrator.
if users.get(user_key) == 'administrator':
  print("-- User '%s' is an administrator: skipping Github user check." % user)
  sys.exit(0)

# Get the files changed in the commits.
cmd = ['git', 'diff-tree', '--name-only', '-r', 'HEAD']
proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

# Loop through the lines of output that the above Git command produced.
for index, line in enumerate(proc.stdout.readlines()):
  change = line.decode('utf-8').strip()
  if index == 0:
    # The first line is the commit ID: nothing to check.
    continue

  # The rest of the lines of output are files that were changed.
  # We only care about certain folders, so skip all others.
  is_protected_folder = False
  for protected_folder in PROTECTED_FOLDERS:
    if change.startswith(protected_folder):
      is_protected_folder = True

  # Test the changed files against the allowed indicators for the user.
  if is_protected_folder:
    indicator_listed = isinstance(users.get(user_key), dict) and 'indicators' in users[user_key]
    indicator_matched = False
    if indicator_listed:
      for indicator in users[user_key]['indicators']:
        if fnmatch.fnmatch(change, '*' + indicator + '*'):
          indicator_matched = True

    if not indicator_listed or not indicator_matched:
      raise RuntimeError("Changed file '%s' is not in list of allowed indicators for user '%s'." % (change, user))

  # If still here, give feedback.
  print("-- change permitted: %s" % change)

# No exceptions, so we report success.
print('Success')
