# import necessary dependencies
import os

from crewai import LLM, Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
from crewai.agents.agent_builder.base_agent import BaseAgent
from ..tools.sandbox_tools import sandbox_tools


def _llm_override() -> LLM | None:
    """Lets all 4 agents' LLM be swapped via .env instead of editing
    agents.yaml, e.g. for local testing with Ollama without spending Gemini
    API credits: set CODEAGENT_LLM=ollama/llama3.2 (and CODEAGENT_LLM_BASE_URL
    if Ollama isn't at the default http://localhost:11434). Unset/remove it
    to fall back to whatever each agent's config in agents.yaml specifies."""
    model = os.environ.get("CODEAGENT_LLM")
    if not model:
        return None
    base_url = os.environ.get("CODEAGENT_LLM_BASE_URL")
    return LLM(model=model, base_url=base_url) if base_url else LLM(model=model)


@CrewBase
class Codeagent():
    """Sage code crew"""
    # set the agents and tasks to a list
    agents: list[BaseAgent]
    tasks: list[Task]

    # crew.py lives in backend/, but the yaml configs live in ../config/
    # (sibling of backend/), since @CrewBase resolves these paths relative
    # to this file's own directory.
    agents_config = "../config/agents.yaml"
    tasks_config = "../config/tasks.yaml"

    # Learn more about YAML configuration files here:
    # Agents: https://docs.crewai.com/concepts/agents#yaml-configuration-recommended
    # Tasks: https://docs.crewai.com/concepts/tasks#yaml-configuration-recommended
    
    # If you would like to add tools to your agents, you can learn more about it here:
    # https://docs.crewai.com/concepts/agents#agent-tools

    # set the engineering lead with an mcp for design
    @agent
    def engineering_lead(self) -> Agent:
        kwargs = dict(
            config=self.agents_config['engineering_lead'],
            verbose=True,
            mcps=["https://mcp.context7.com/mcp"]
        )
        if (llm := _llm_override()) is not None:
            kwargs["llm"] = llm
        return Agent(**kwargs)

    # set the full stack engineer
    @agent
    def full_stack_engineer(self) -> Agent:
        kwargs = dict(
            config=self.agents_config['full_stack_engineer'],
            verbose=True,
            tools=sandbox_tools
        )
        if (llm := _llm_override()) is not None:
            kwargs["llm"] = llm
        return Agent(**kwargs)

    # set the test engineer
    @agent
    def test_engineer(self) -> Agent:
        kwargs = dict(
            config=self.agents_config['test_engineer'],
            verbose=True,
            tools=sandbox_tools
        )
        if (llm := _llm_override()) is not None:
            kwargs["llm"] = llm
        return Agent(**kwargs)

    # set the security engineer
    @agent
    def security_engineer(self) -> Agent:
        kwargs = dict(
            config=self.agents_config['security_engineer'],
            verbose=True,
            tools=sandbox_tools
        )
        if (llm := _llm_override()) is not None:
            kwargs["llm"] = llm
        return Agent(**kwargs)

    # set the design task
    @task
    def design_task(self) -> Task:
        return Task(
            config=self.tasks_config['design_task']
        )

    # set the code task
    @task
    def code_task(self) -> Task:
        return Task(
            config=self.tasks_config['code_task'],
        )

    # call the test task
    @task
    def test_task(self) -> Task:
        return Task(
            config=self.tasks_config['test_task'],
        ) 

    # call the security task
    @task
    def security_task(self) -> Task:
        return Task(
            config=self.tasks_config['security_task'],
        )

    # create the agent
    @crew
    def crew(self) -> Crew:
        """Creates the Codeagent crew"""
        # To learn how to add knowledge sources to your crew, check out the documentation:
        # https://docs.crewai.com/concepts/knowledge#what-is-knowledge
        # set the agents, tasks, and process
        return Crew(
            agents=self.agents, # Automatically created by the @agent decorator
            tasks=self.tasks, # Automatically created by the @task decorator
            process=Process.sequential,
            verbose=True,
            tracing=True
        )
