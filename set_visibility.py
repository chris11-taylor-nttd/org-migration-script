import sys
from enum import Enum
import logging
import requests

from migrate_repo import get_github_instance, github_headers

class Visibility(str, Enum):
    PUBLIC = "public"
    PRIVATE = "private"
    INTERNAL = "internal"

ORG = "launchbynttdata"

if __name__ == "__main__":
    try:
        repo_name = sys.argv[1]
        visibility = sys.argv[2]        
    except Exception:
        print("Usage: python3 set_visibility.py <repo name> <visibility>")
        exit(-1)
    
    viz = Visibility(visibility)
    
    g = get_github_instance(token_suffix=ORG)
    repo = g.get_organization(login=ORG).get_repo(repo_name)
    

    url = f"https://api.github.com/repos/{ORG}/{repo.name}"
    response = requests.post(url=url, headers=github_headers(), json={"private": False if viz == Visibility.PUBLIC else True, visibility: viz.value})
    print(response.status_code, repo.html_url)