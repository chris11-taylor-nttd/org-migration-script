import logging
import os
import pathlib
import shutil

from git.repo import Repo
from github import Auth, Github
from github.Organization import Organization
from github.Repository import Repository

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s\t%(name)s\t%(levelname)s\t%(message)s",
    datefmt="%F %T %Z",
)
logger = logging.getLogger("clone_all")
logging.getLogger("git").setLevel(logging.INFO)
logging.getLogger("urllib3").setLevel(logging.INFO)

ORG = "launchbynttdata"


def read_github_token(token_suffix: str | None = None) -> str:
    env_var_name = "GITHUB_TOKEN"
    if token_suffix:
        env_var_name += f"_{token_suffix.replace('-', '_')}"
    try:
        return os.environ[env_var_name]
    except KeyError:
        raise RuntimeError(
            f"ERROR: The {env_var_name} environment variable is not set. "
            "Please set it to a valid GitHub token."
        )


def get_github_instance(
    token: str | None = None, token_suffix: str | None = None
) -> Github:
    if not token:
        token = read_github_token(token_suffix=token_suffix)
    auth = Auth.Token(token)
    return Github(auth=auth)


def create_work_dir(
    root_path: pathlib.Path = pathlib.Path.cwd(),
) -> pathlib.Path:
    work_dir = root_path.joinpath("work")
    work_dir.mkdir(exist_ok=True)
    logger.info(f"Using working directory {work_dir}")
    return work_dir


def get_org_repositories(
    organization: Organization, name_filter: str = ""
) -> list[Repository]:
    all_repos = [r for r in organization.get_repos()]
    return [r for r in all_repos if r.name.startswith(name_filter)]


def clone_repository(repo_name: str, work_dir: pathlib.Path, org: str = ORG) -> Repo:
    token = read_github_token(org)
    repo_url = f"https://{token}:x-oauth-basic@github.com/{org}/{repo_name}.git"
    repo_path = work_dir.joinpath(repo_name)

    if repo_path.exists():
        logger.info(
            f"Path {repo_path} already exists, attempting to reset to latest main..."
        )
        try:
            return reset_to_main(repo_path)
        except Exception as e:
            logger.warning(
                f"Failed to reset {repo_name} to main: {e}. " "Deleting and re-cloning."
            )
            shutil.rmtree(path=repo_path)

    logger.info(f"Cloning https://github.com/{org}/{repo_name}.git to {repo_path}")
    return Repo.clone_from(url=repo_url, to_path=repo_path)


def reset_to_main(repo_path: pathlib.Path) -> Repo:
    repo = Repo(repo_path)
    repo.git.fetch("--all")
    repo.git.checkout("main")
    repo.git.reset("--hard", "origin/main")
    repo.git.clean("-fd")
    logger.info(f"Successfully reset {repo_path.name} to latest origin/main")
    return repo


def main(repo_name_prefix: str = "tf-") -> int:
    work_dir = create_work_dir()

    try:
        github_object = get_github_instance(token_suffix=ORG)
    except Exception:
        logger.exception("Failed to retrieve Github instance!")
        return 1

    org = github_object.get_organization(login=ORG)
    all_repositories = get_org_repositories(
        organization=org, name_filter=repo_name_prefix
    )
    logger.info(
        f"Found {len(all_repositories)} repositories matching '{repo_name_prefix}*'"
    )

    failed = []
    for repository in all_repositories:
        try:
            clone_repository(repo_name=repository.name, work_dir=work_dir)
        except Exception as e:
            logger.exception(f"Failed to clone {repository.name}: {e}")
            failed.append(repository.name)

    if failed:
        logger.error(f"Failed to clone {len(failed)} repositories: {', '.join(failed)}")
        return 1

    logger.info(
        f"Successfully cloned/updated {len(all_repositories) - len(failed)} repositories"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
