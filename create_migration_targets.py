import pathlib
import json

from migrate_repo import load_repo_rename_map, get_github_instance

g = get_github_instance(token_suffix="launchbynttdata")
org = g.get_organization("launchbynttdata")
rename_map = load_repo_rename_map()

for target_repo_name in rename_map.values():
    try:
        org.get_repo(name=target_repo_name)
    except Exception as e:
        print(f"Creating {target_repo_name}... ", end="")
        created = org.create_repo(name=target_repo_name, allow_merge_commit=False, allow_rebase_merge=False, allow_squash_merge=True, allow_update_branch=True, delete_branch_on_merge=True)
        print(created.html_url)