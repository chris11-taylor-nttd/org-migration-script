from migrate_repo import get_github_instance

g = get_github_instance(token_suffix="launchbynttdata")

consider_prefixes = [
    "tf-",
    "lcaf-",
    "helm-",
    "launch-",
    "actions-",
]

all_repos = [r for r in g.get_organization("launchbynttdata").get_repos() if any([r.name.startswith(prefix) for prefix in consider_prefixes])]

for repo in all_repos:
    allow_merge = repo.allow_merge_commit
    allow_rebase = repo.allow_rebase_merge
    allow_update = repo.allow_update_branch
    merge_delete = repo.delete_branch_on_merge
    if not allow_update or not merge_delete or allow_merge or allow_rebase:
        print(f"{repo.name.ljust(80)} {allow_merge} {allow_rebase} {allow_update} {merge_delete}")
        repo.edit(allow_auto_merge=False, allow_squash_merge=True, allow_rebase_merge=False, allow_merge_commit=False, allow_update_branch=True, delete_branch_on_merge=True)
