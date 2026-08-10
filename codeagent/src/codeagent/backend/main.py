#!/usr/bin/env python
# add necessary dependencies
import sys
import warnings
from pathlib import Path
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.messages import HumanMessage
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from datetime import datetime
from codeagent.backend.crew import Codeagent
from codeagent.backend.guardrail import screen_requirements
import json
from dotenv import load_dotenv

load_dotenv()

# filter for syntax warnings
warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")


# Depending on the model/response shape, a message's .content is either a
# plain string or a list of content blocks (e.g.
# [{"type": "text", "text": "...", "extras": {...}}]) -- normalize to a
# plain string so callers (and _redact_secrets, which expects a string)
# don't choke on the list form.
def _message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return str(content)


# get the topic header
def get_topic_header(requirements):
    # call gemini to get the topic header of the project based on the requirements
    # timeout so a stalled request fails fast instead of hanging the UI
    # indefinitely (the caller's try/except then shows a friendly error)
    llm = ChatGoogleGenerativeAI(temperature=0, model="gemini-3.5-flash", timeout=30)
    # create the agent
    agent = create_agent(model=llm)
    # call the agent
    result = agent.invoke({
        "messages": HumanMessage(
            content=f"Give me a topic heading based on the requirements of the project: {requirements}"
        )
    })
    # create_agent() without response_format only returns "messages", not
    # "structured_response" (that key only appears when a response_format
    # schema is passed to create_agent). Pull the plain text of the agent's
    # final reply instead.
    return _message_text(result["messages"][-1].content)


# answer a standalone coding/security question directly, without spinning up
# the full design/build/test/security crew (see guardrail.py's intent field)
def answer_question(question: str) -> str:
    # timeout so a stalled request fails fast instead of hanging the UI
    # indefinitely (the caller's try/except then shows a friendly error)
    llm = ChatGoogleGenerativeAI(temperature=0, model="gemini-3.5-flash", timeout=30)
    agent = create_agent(model=llm)
    result = agent.invoke({
        "messages": HumanMessage(
            content=(
                "You are a helpful coding and software-security assistant. "
                f"Answer the following question clearly and concisely:\n\n{question}"
            )
        )
    })
    return _message_text(result["messages"][-1].content)


# method that runs the agent
def run():
    """
    Run the crew.
    """
    # prompt the user for what they want to build today
    requirements = input("what do you want to build today? ")

    # screen the request before it reaches Gemini or the crew
    guard = screen_requirements(requirements)
    if not guard.allowed:
        print(guard.message)
        return

    # the input is the requirements and the topic header
    inputs = {
        "requirements": requirements,
        "topic": get_topic_header(requirements),
    }

    # try to call the coding agent
    try:
        Codeagent().crew().kickoff(inputs=inputs)
    except Exception as e:
        raise Exception(f"An error occurred while running the crew: {e}")

# start the auth/FastAPI backend (main_endpoints.py) with uvicorn
def run_api(host: str = "127.0.0.1", port: int = 8000) -> None:
    """
    Run the FastAPI auth backend (main_endpoints:app) with uvicorn.

    main_endpoints.py / routers/auth.py use bare imports (`from models import
    Users`, `from database import ...`) rather than package-relative ones, so
    the app must be loaded with backend/ itself on sys.path -- passed here as
    uvicorn's app_dir -- rather than as part of the codeagent.backend package.
    """
    import uvicorn

    backend_dir = Path(__file__).parent
    uvicorn.run("main_endpoints:app", host=host, port=port, app_dir=str(backend_dir))


# run the app via the textual terminal
def run_tui():
    """
    Run the crew via the Textual terminal UI.
    """
    # import the code agent app
    from codeagent.frontend.terminal import CodeagentApp
    # run the app
    CodeagentApp().run()


# train the crew so they know how to build the correct product
def train():
    """
    Train the crew for a given number of iterations.
    """
    # ask the user what they want to build
    requirements = input("what do you want to build today? ")
    # get the requirements and topic header
    inputs = {
        "requirements": requirements,
        "topic": get_topic_header(requirements),
    }
    # try to train the agents
    try:
        Codeagent().crew().train(n_iterations=int(sys.argv[1]), filename=sys.argv[2], inputs=inputs)
    # otherwise throw an exception
    except Exception as e:
        raise Exception(f"An error occurred while training the crew: {e}")

# replay a certain step if the code was not generated properly
def replay():
    """
    Replay the crew execution from a specific task.
    """
    # try to replay the agents
    try:
        Codeagent().crew().replay(task_id=sys.argv[1])
    # otherwise throw an exception
    except Exception as e:
        raise Exception(f"An error occurred while replaying the crew: {e}")

# a test method that ensures that the code taht is produced is accurate
def test():
    """
    Test the crew execution and returns the results.
    """
    # assk the user what they want to build today
    requirements = input("what do you want to build today? ")
    # set the input to have the requirements, and topic of teh the requirements
    inputs = {
        "requirements": requirements,
        "topic": get_topic_header(requirements),
    }

    # try to check the agents code
    try:
        Codeagent().crew().test(n_iterations=int(sys.argv[1]), eval_llm=sys.argv[2], inputs=inputs)

    # otherwise raise and exception and say an error occured
    except Exception as e:
        raise Exception(f"An error occurred while testing the crew: {e}")

# run the trigger of the crew
def run_with_trigger():
    """
    Run the crew with trigger payload.
    """
    # if the length of the trigger is < 2: raise an exception
    if len(sys.argv) < 2:
        raise Exception("No trigger payload provided. Please provide JSON payload as argument.")

    # try to trigger the json payload
    try:
        trigger_payload = json.loads(sys.argv[1])
    # if there is a decoding error, throw an error saying invalid json payload provided
    except json.JSONDecodeError:
        raise Exception("Invalid JSON payload provided as argument")

    # prompt user of what they want to build today
    requirements = input("what do you want to build today? ")

    # screen the request before it reaches Gemini or the crew
    guard = screen_requirements(requirements)
    if not guard.allowed:
        raise Exception(guard.message)

    # get the inputs of crewai_trigger_payload, requirements, and topic
    inputs = {
        "crewai_trigger_payload": trigger_payload,
        "requirements": requirements,
        "topic": get_topic_header(requirements),
    }
    # kickoff the agent crew
    try:
        result = Codeagent().crew().kickoff(inputs=inputs)
        # return the result of the agents
        return result
    # otherwise throw an exception saying an error occured
    except Exception as e:
        raise Exception(f"An error occurred while running the crew with trigger: {e}")
