from functools import partial
import pathlib
import sys
import logging
import os
import itertools
import shutil
import re

from semver import Version
from git.exc import GitCommandError
from github import Auth, Github
from github.Repository import Repository
from github.Organization import Organization

from git.repo import Repo

from migrate_repo import shell_command

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s\t%(name)s\t%(levelname)s\t%(message)s",
    datefmt="%F %T %Z",
)
logger = logging.getLogger("tf_registry_replacer")
logging.getLogger("git").setLevel(logging.INFO)
logging.getLogger("urllib3").setLevel(logging.INFO)

DISCOVERY_FORBIDDEN_DIRECTORIES = [
    ".git",
    "components",
    ".repo",
    "__pycache__",
    ".venv",
    ".terraform",
    ".terragrunt-cache",
]

ORG = "launchbynttdata"

TEMPLATES_ROOT = pathlib.Path.cwd().joinpath("templates")

# REGISTRY_BASE_URL = "d2lqlh14iel5k2.cloudfront.net"
REGISTRY_BASE_URL = "terraform.registry.launch.nttdata.com"

SOURCE_EXPRESSION = re.compile(r"^(?P<indent>\s*)source(?P<spacing>\s*)=\s*\"(?P<source_url>.+)\"$", flags=re.IGNORECASE | re.MULTILINE)
URL_EXPRESSION = re.compile(r"(?P<git>git::)(?P<protocol>https?)://(?P<host>\w+\.\w+)/(?P<organization>.+)/(?P<repo_name>[\w_-]+).?g?i?t?\?ref=(?P<version>[\d\.?]+)", flags=re.IGNORECASE | re.MULTILINE)
REGISTRY_EXPRESSION = re.compile(r"([\w\d-]+//?)+[\w\d-]+", flags=re.IGNORECASE)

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


def github_headers(token_suffix: str | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {read_github_token(token_suffix=token_suffix)}"}


def get_github_instance(
    token: str | None = None, token_suffix: str | None = None
) -> Github:
    if not token:
        token = read_github_token(token_suffix=token_suffix)
    auth = Auth.Token(token)
    return Github(auth=auth)


def create_work_dir(root_path: pathlib.Path = pathlib.Path.cwd()) -> pathlib.Path:
    work_dir = root_path.joinpath("work")
    work_dir.mkdir(exist_ok=True)
    logger.info(f"Using working directory {work_dir}")
    return work_dir


def discover_files(
    root_path: pathlib.Path,
    filename_partial: str = "",
    forbidden_directories: list[str] = None,
) -> list[pathlib.Path]:
    """Recursively discovers files underneath a top level root_path that match a partial name.

    Args:
        root_path (pathlib.Path): Top level directory to search
        filename_partial (str, optional): Case-insensitive part of the filename to search. Defaults to "", which will return all files. This partial search uses an 'in' expression, do not use a wildcard.
        forbidden_directories (list[str], optional): List of strings to match in directory names that will not be traversed. Defaults to None, which forbids traversal of some common directories (.git, .terraform, etc.). To search all directories, pass an empty list.

    Returns:
        list[pathlib.Path]: List of pathlib.Path objects for files matching filename_partial.
    """
    if forbidden_directories is None:
        forbidden_directories = DISCOVERY_FORBIDDEN_DIRECTORIES

    directories = [
        d
        for d in root_path.iterdir()
        if d.is_dir() and not d.name.lower() in forbidden_directories
    ]
    files = [
        f
        for f in root_path.iterdir()
        if not f.is_dir() and filename_partial in f.name.lower()
    ]
    files.extend(
        list(
            itertools.chain.from_iterable(
                [
                    discover_files(
                        root_path=d,
                        filename_partial=filename_partial,
                        forbidden_directories=forbidden_directories,
                    )
                    for d in directories
                ]
            )
        )
    )
    return files


def clone_source_repository(source_repo_name: str, work_dir: pathlib.Path, source_org: str|None = None) -> Repo:
    if not source_org: 
        source_org = ORG
    token = read_github_token(source_org)
    source_repo_url = f"https://{token}:x-oauth-basic@github.com/{source_org}/{source_repo_name}.git"
    source_repo_path = work_dir.joinpath(source_repo_name)
    if source_repo_path.exists():
        logger.error(
            f"Path {source_repo_path} already exists, deleting prior to clone!"
        )
        shutil.rmtree(path=source_repo_path)
    logger.info(f"Cloning https://github.com/{source_org}/{source_repo_name}.git to {source_repo_path}")
    return Repo.clone_from(url=source_repo_url, to_path=source_repo_path)


def source_repo_object(source_repo_path: pathlib.Path) -> Repo:
    return Repo(path=source_repo_path)


def tags_to_semantic_versions(repository: Repo) -> list[Version]:
    versions = []
    for tag in repository.tags:
        try:
            versions.append(Version.parse(tag.name))
        except Exception as e:
            logger.warning(f"Couldn't parse tag {tag} as a semantic version: {e}")
    return versions

def latest_version(versions: list[Version]) -> Version:
    return max(versions)

def get_org_repositories(organization: Organization, name_filter: str = "") -> list[Repository]:
    all_repos = [r for r in organization.get_repos()]
    return [r for r in all_repos if name_filter in r.name]

def move_tag_forward(repo: Repo, tag_name: str) -> None:
    repo.git.tag("-d", tag_name)
    repo.git.tag(tag_name)
    repo.git.push("origin", tag_name, "-f")
    logger.info(f"Tag {tag_name} has been updated with the latest.")


def parse_standard_repo_name(repo_name: str) -> tuple[str, str, str]:
    split_name = repo_name.split('-')
    return split_name[1], split_name[2], split_name[3]

def parse_repo_url(repo_url: str) -> tuple[str, str, str, str]:
    matches = URL_EXPRESSION.search(string=repo_url)
    split_repo_name = matches['repo_name'].split("-")
    
    semantic_version = Version.parse(matches['version'])

    return split_repo_name[1], split_repo_name[2], split_repo_name[3], f"{semantic_version.major}.{semantic_version.minor}"


def transform_proxy(match: re.Match, repo_name: str) -> str:
    indent = match['indent']
    spacing = match['spacing']
    source_url = match['source_url']
    if source_url == "../.." or source_url == "../../":
        # provider, module_type, resource = parse_standard_repo_name(repo_name=repo_name)
        # return f"{indent}source  = \"{REGISTRY_BASE_URL}/{module_type}/{resource}/{provider}\"\n{indent}version = \"~> 1.0\""

        # For this first pass, we don't actually want to update examples to use the registry; this causes a problem when
        # changes to the module and examples are submitted and the example tries to pull from the released modules, not its local changes
        return f"{indent}source{spacing}= \"{source_url}\""
    elif source_url.startswith("d2lqlh14iel5k2.cloudfront.net"):
        return f"{indent}source{spacing}= \"{source_url.replace('d2lqlh14iel5k2.cloudfront.net', 'terraform.registry.launch.nttdata.com')}\""
    elif source_url.startswith("terraform.registry.launch.nttdata.com"):
        return f"{indent}source{spacing}= \"{source_url}\""
    elif REGISTRY_EXPRESSION.match(source_url):
        # Already has a TF registry source.
        return f"{indent}source{spacing}= \"{source_url}\""
    else:
        provider, module_type, resource, version = parse_repo_url(repo_url=source_url)
        return f"{indent}source{spacing}= \"{REGISTRY_BASE_URL}/{module_type}/{resource}/{provider}\"\n{indent}version = \"~> {version}\""


def apply_terraform_registry(repo: Repo):
    tf_files = discover_files(root_path=pathlib.Path(repo.working_dir), filename_partial=".tf")
    
    for tf_file in tf_files:
        if tf_file.name == "versions.tf":
            continue
        tf_file_contents = tf_file.read_text()
        tf_file_contents_original = tf_file_contents
        transform = partial(transform_proxy, repo_name=pathlib.Path(repo.working_dir).name)
        tf_file_contents = re.sub(pattern=SOURCE_EXPRESSION, repl=transform, string=tf_file_contents)
        if tf_file_contents_original != tf_file_contents:
            tf_file.write_text(tf_file_contents)
            logger.info(f"Wrote new {tf_file.name}")


def add_commit_retag_push(repo: Repo, latest_tag_name: str):
    try:
        repo.git.add(all=True)
        repo.git.commit("-m", "Automation: cutover to Launch Terraform Registry")
    except GitCommandError as gce:
        try:
            repo.git.add(all=True)
            repo.git.commit("-m", "Automation: cutover to Launch Terraform Registry")
        except GitCommandError as gce:
            if 'Your branch is up to date with' in str(gce):
                logger.warning(f"Already up to date; no changes made to branch main for {pathlib.Path(repo.working_dir).name}")
                move_tag_forward(repo=repo, tag_name=latest_tag_name)
                return
            else:
                raise RuntimeError(f"Failed to add/commit a second time: {gce}") from gce
        except Exception as e:
            raise RuntimeError(f"Failed to add/commit a second time: {e}") from e
    except Exception as e:
        raise RuntimeError(f"Failed to add/commit: {e}") from e
    repo.git.push("origin", "main", "-f")
    logger.info(f"Pushed updated branch main for {pathlib.Path(repo.working_dir).name}")
    move_tag_forward(repo=repo, tag_name=latest_tag_name)

def main(organization_name: str = None, repo_name_filter: str = "") -> int:
    if not organization_name:
        organization_name = ORG

    work_dir = create_work_dir()

    try:
        github_object = get_github_instance(token_suffix=organization_name)
    except Exception as e:
        logger.exception("Failed to retrieve Github instance!")
        return -1
    
    try:
        all_repositories = get_org_repositories(organization=github_object.get_organization(login=organization_name), name_filter=repo_name_filter)
    except Exception as e:
        logger.exception("Failed to retrieve Github Repositories!")
        return -2 

    outcomes = []
    for repository in all_repositories:
        try:
            source_repo_object = clone_source_repository(
                source_repo_name=repository.name, work_dir=work_dir, source_org=organization_name
            )
            
            if not 'main' in source_repo_object.branches:
                outcomes.append(f"{repository.name} has no main branch, no action will be taken!")
                continue

            if not pathlib.Path(source_repo_object.working_dir).joinpath("Makefile").exists():
                outcomes.append(f"{repository.name} has no Makefile, no action will be taken!")
                continue

            try:
                configure_return_code = shell_command(source_repo=source_repo_object, command=["make", "configure"], raise_on_failure=True)
            except Exception as e:
                raise RuntimeError(f"Failed to configure {repository.name}: {e}")

            apply_terraform_registry(source_repo_object)
            latest_tag = latest_version(tags_to_semantic_versions(source_repo_object))
            add_commit_retag_push(repo=source_repo_object, latest_tag_name=latest_tag)
            
        except Exception as e:
            logger.exception(repository.name)
            outcomes.append(f"EXCEPTION for {repository.name}: {e}")

    print("\n".join(outcomes))

if __name__ == "__main__":
    try:
        org = sys.argv[1]
    except: 
        org = ORG
    
    try:
        repo_name_filter = sys.argv[2]
    except:
        repo_name_filter = ""
    
    result = main(organization_name=org, repo_name_filter=repo_name_filter)
    exit(code=result)
