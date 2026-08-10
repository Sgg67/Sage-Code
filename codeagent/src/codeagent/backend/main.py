#!/usr/bin/env python
# add necessary dependencies
import sys
import warnings
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.messages import HumanMessage
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from datetime import datetime
from codeagent.backend.crew import Codeagent
import json
from dotenv import load_dotenv

load_dotenv()

# filter for syntax warnings
warnings.filterwarnings("ignore", category=SyntaxWarning, module="pysbd")


# get the topic header
def get_topic_header(requirements):
    # call gemini to get the topic header of the project based on the requirements
    llm = ChatGoogleGenerativeAI(temperature=0, model="gemini-3.5-flash")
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
    return result["messages"][-1].content


# method that runs the agent
def run():
    """
    Run the crew.
    """
    # prompt the user for what they want to build today
    requirements = input("what do you want to build today? ")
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
