# add necessary modules
from crewai.tools import tool
from pathlib import Path
import shutil
import subprocess

# set the path of the sandbox directory
SANDBOX_DIR = Path(__file__).parents[3] / "sandbox"
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

# function that resets the sandbox and adds the necessary dependencies
def reset_sandbox() -> None:
    """Wipe the sandbox and re-intialize it as a fresh uv project with fastapi,
    bcrypt, oauth2, sqlalchemy, and the pytest/bandit tooling the test_engineer
    and security_engineer agents rely on to run tests and scans."""
    # if the sandbox directory exists empty the directory
    if SANDBOX_DIR.exists():
        shutil.rmtree(SANDBOX_DIR)
    SANDBOX_DIR.mkdir(parents=True)

    # intialize the project and add necessary dependencies
    subprocess.run(["uv", "init", "--bare", "--python", "3.12"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "fastapi"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "bcrypt"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "oauth2"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "sqlalchemy"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "python-jose[cryptography]==3.5.0"], cwd=SANDBOX_DIR, check=True)
    # pytest runs unit/integration tests; bandit is the open-source security
    # scanner the design/tasks require the security_engineer to run.
    subprocess.run(["uv", "add", "--dev", "pytest"], cwd=SANDBOX_DIR, check=True)
    subprocess.run(["uv", "add", "--dev", "bandit"], cwd=SANDBOX_DIR, check=True)

# list all the files in the sandbox
@tool("List Sandbox Files")
def list_sandbox_files() -> str:
    """
    List the filenames currently in the sandbox directory.

    Returns:
        A new-line seperated list of filenames, or a message if 
        the sandbox is empty.
    """
    # sort the sandboxes by name
    names = sorted(p.name for p in SANDBOX_DIR.iterdir())
    # return the list of sandboxes
    return "\n".join(names) if names else "The sandbox is empty."

# read the sandbox files
@tool("Read Sandbox File")
# read the sandbox 
def read_sandbox_file(filename: str) -> str:
    """
    Read and return the text contents of a file in the sandbox directory.

    Args:
        filename: The name of the file to read(e.g "solution.py").

    Returns: The file's contents, or a message if the file does not exist.
    """

    # get the filepath of the sandbox
    path = SANDBOX_DIR / filename
    # if the file path does not exist, return no such file in sandbox
    if not path.is_file():
        return f"No such file in the sandbox: {filename}"
    # return the file
    return path.read_text()

# write the file to the sandbox
@tool("write Sandbox File")
def write_sandbox_file(filename: str, content: str) -> str:
    """
    Write text to a file in the sandbox directory, replacing any existing
    file with the same name.

    Args:
        filename: The name of the file to write(e.g. "solution.py").
        content: The text content to write.
    Returns:
        A confirmation message.
    """

    # get the path of the file
    path = SANDBOX_DIR / filename
    # write to the file
    path.write_text(content)
    # return the amount of characters returned to the file
    return f"Wrote {len(content)} characters to {filename}."

# a function that runs the python file in the sandbox
@tool("Run Sandbox Python File")
def run_sandbox_python(filename: str) -> str:
    """
    Execute a Python file from the sandbox directory using the local uv
    install, with the sandbox as the working directory, running the code
    in the sandbox's uv project, and return whatever the script printed
    to stdout.

    Args:
        filename: The name of the Python file to run (e.g. "solution.py").
    Returns:
        The text printed to stdout by the executed script.
    """
    # run the file with uv
    result = subprocess.run(
        ["uv", "run", filename],
        cwd=SANDBOX_DIR,
        capture_output=True,
        text=True,
        timeout=300,
    )
    # return the result
    return result.stdout

# set all the sandbox tools
sandbox_tools = [list_sandbox_files, read_sandbox_file, write_sandbox_file, run_sandbox_python]

# this function does not cache results
def _never_cache(*_args, **_kwargs) -> bool:
    return False

# Sandbox state changes between calls (files appear/change/run), so caching tool
# results would feed agents stale data. Opt out of CrewAI's default tool caching.
for _t in sandbox_tools:
    _t.cache_function = _never_cache