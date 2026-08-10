# add necessary modules
from crewai.tools import tool
from pathlib import Path
import os
import shlex
import shutil
import subprocess

# set the path of the sandbox directory
SANDBOX_DIR = Path(__file__).parents[3] / "sandbox"
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

# resolve a filename to a path guaranteed to stay inside SANDBOX_DIR, so an
# agent (whether by its own action or a prompt-injected one) can't read/write
# outside the sandbox via "../../.env", an absolute path, or a symlink --
# Path.__truediv__ with an absolute right-hand side silently replaces the
# base entirely, so this must be checked, not just joined.
class SandboxPathError(ValueError):
    pass


def _resolve_in_sandbox(filename: str) -> Path:
    candidate = (SANDBOX_DIR / filename).resolve()
    sandbox_root = SANDBOX_DIR.resolve()
    if candidate != sandbox_root and sandbox_root not in candidate.parents:
        raise SandboxPathError(
            f"'{filename}' resolves outside the sandbox directory and is not allowed."
        )
    return candidate


# uv's cache and this project live on volumes/paths that don't support
# hardlinking (e.g. a redirected Downloads folder), so every `uv` install
# prints "Failed to hardlink files... falling back to full copy". The
# fallback is harmless, but telling uv to copy up front skips the failed
# attempt and the warning noise. Applies to every `uv` subprocess call
# below and in run_sandbox_python, since they inherit this process's env.
os.environ.setdefault("UV_LINK_MODE", "copy")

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

    # Without this, `bandit -r .` recursively scans .venv/Lib/site-packages
    # too -- thousands of third-party files, ~2 minutes, and a flood of
    # findings in dependency code that have nothing to do with the app the
    # agents wrote. Bandit auto-discovers a `.bandit` ini file by walking the
    # scan target, so this applies with no extra flags the agent has to
    # remember to pass.
    # Paths must be `./`-prefixed (or absolute) -- a bare ".venv" doesn't
    # match bandit's path-prefix exclusion check and silently scans it anyway.
    (SANDBOX_DIR / ".bandit").write_text("[bandit]\nexclude = ./.venv,./.git\n")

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

    # get the filepath of the sandbox, rejecting anything that escapes it
    try:
        path = _resolve_in_sandbox(filename)
    except SandboxPathError as exc:
        return str(exc)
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

    # get the path of the file, rejecting anything that escapes the sandbox
    try:
        path = _resolve_in_sandbox(filename)
    except SandboxPathError as exc:
        return str(exc)
    # write to the file
    path.write_text(content)
    # return the amount of characters returned to the file
    return f"Wrote {len(content)} characters to {filename}."

# install an additional dependency into the sandbox's uv project
@tool("Install Sandbox Package")
def install_sandbox_package(package: str) -> str:
    """
    Add and install a Python package into the sandbox's uv project, so it
    can be imported by code in the sandbox. Use this whenever your design
    needs a package that isn't already installed (e.g. flask, pyjwt) --
    reset_sandbox() only pre-installs fastapi, bcrypt, oauth2, sqlalchemy,
    python-jose, pytest, and bandit, so anything else must be installed
    explicitly with this tool before you import it, or `uv run` will fail
    with a ModuleNotFoundError.

    Args:
        package: The package name to install (e.g. "flask", "pyjwt"), or
            "package-name --dev" to add it as a dev-only dependency.
    Returns:
        The combined stdout/stderr and exit code of `uv add`, so you can
        confirm the install actually succeeded before relying on it.
    """
    # get the args for a command you may have to install
    args = shlex.split(package)
    # install a necessary dependency that is necessary for the application to run
    result = subprocess.run(
        ["uv", "add", *args],
        cwd=SANDBOX_DIR,
        capture_output=True,
        text=True,
        timeout=300,
    )
    # otherwise return and exit code signifying that an error occured
    return (
        f"exit code: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )


# a function that runs the python file in the sandbox
@tool("Run Sandbox Python File")
def run_sandbox_python(command: str) -> str:
    """
    Execute a command from the sandbox directory using the local uv install,
    with the sandbox as the working directory, running it in the sandbox's
    uv project, and return what it printed. To install a new package, use
    the "Install Sandbox Package" tool instead of running "uv add ..." here.

    Args:
        command: A Python filename to run (e.g. "solution.py"), or a full
            command line including arguments (e.g. "pytest -v" or
            "bandit -r ."). Split on whitespace and passed to `uv run` as
            separate arguments -- not run through a shell.
    Returns:
        The combined stdout/stderr and exit code of the executed command,
        so failures (e.g. a missing target argument) are visible instead of
        silently discarded.
    """
    # split into argv tokens so multi-arg commands (e.g. "bandit -r .")
    # reach uv run as separate arguments instead of one invalid token
    args = shlex.split(command)
    # run the command with uv
    result = subprocess.run(
        ["uv", "run", *args],
        cwd=SANDBOX_DIR,
        capture_output=True,
        text=True,
        timeout=300,
    )
    # surface stdout, stderr, and exit code -- returning stdout alone hid
    # failures (e.g. "program not found") from the calling agent
    return (
        f"exit code: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )

# set all the sandbox tools
sandbox_tools = [
    list_sandbox_files,
    read_sandbox_file,
    write_sandbox_file,
    install_sandbox_package,
    run_sandbox_python,
]

# this function does not cache results
def _never_cache(*_args, **_kwargs) -> bool:
    return False

# Sandbox state changes between calls (files appear/change/run), so caching tool
# results would feed agents stale data. Opt out of CrewAI's default tool caching.
for _t in sandbox_tools:
    _t.cache_function = _never_cache