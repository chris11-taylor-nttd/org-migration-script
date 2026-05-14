from enum import Enum
import logging
import os

from github import Auth, Github
from github.Repository import Repository
from github.Team import Team
from github.Organization import Organization


logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s\t%(name)s\t%(levelname)s\t%(message)s",
    datefmt="%F %T %Z",
)
logger = logging.getLogger("repo_prep")
logging.getLogger("git").setLevel(logging.INFO)
logging.getLogger("urllib3").setLevel(logging.INFO)


class GithubPermission(str, Enum):
    PULL = "pull"
    TRIAGE = "triage"
    PUSH = "push"
    MAINTAIN = "maintain"
    ADMIN = "admin"


def read_github_token(token_suffix: str | None = None) -> str:
    env_var_name = "GITHUB_TOKEN"
    if token_suffix:
        env_var_name += f"_{token_suffix.replace('-', '_')}"
    try:
        return os.environ[env_var_name]
    except KeyError:
        raise RuntimeError(
            f"ERROR: The {env_var_name} environment variable is not set. You must set this environment variable with the contents of your GitHub Personal Access Token (PAT) to use this script."
        )

def get_github_instance(
    token: str | None = None, token_suffix: str | None = None
) -> Github:
    if not token:
        token = read_github_token(token_suffix=token_suffix)
    auth = Auth.Token(token)
    return Github(auth=auth)


def configure_repo_permissions(
    repository: Repository, team: Team, permission: GithubPermission
):
    logger.info(f"Applying {permission} for {team} to {repository}")
    team.update_team_repository(repo=repository, permission=permission.value)

def assign_migration_group_admin_permissions(
    organization: Organization, repositories: list[Repository]
):
    migration_team = organization.get_team_by_slug("aws-migrations")
    for repository in repositories:
        configure_repo_permissions(
            repository=repository,
            team=migration_team,
            permission=GithubPermission.ADMIN,
        )

def get_existing_repositories(organization: Organization) -> list[Repository]:
    return organization.get_repos()

if __name__ == "__main__":
    g = get_github_instance(token_suffix="nexient-llc")
    organization = g.get_organization("nexient-llc")
    all_repos = [repo for repo in get_existing_repositories(organization=organization)]
    aws_repos = [repo for repo in all_repos if repo.name.startswith("tf-sumologic-")]
    assign_migration_group_admin_permissions(organization=organization, repositories=aws_repos)
