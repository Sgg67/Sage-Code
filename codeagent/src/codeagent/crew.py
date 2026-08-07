# import necessary dependencies
from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
from crewai.agents.agent_builder.base_agent import BaseAgent
from .tools.sandbox_tools import sandbox_tools
@CrewBase
class Codeagent():
    """Sage code crew"""
    # set the agents and tasks to a list
    agents: list[BaseAgent]
    tasks: list[Task]

    # Learn more about YAML configuration files here:
    # Agents: https://docs.crewai.com/concepts/agents#yaml-configuration-recommended
    # Tasks: https://docs.crewai.com/concepts/tasks#yaml-configuration-recommended
    
    # If you would like to add tools to your agents, you can learn more about it here:
    # https://docs.crewai.com/concepts/agents#agent-tools

    # set the engineering lead with an mcp for design
    @agent
    def engineering_lead(self) -> Agent:
        return Agent(
            config=self.agents_config['engineering_lead'],
            verbose=True,
            mcps=["https://mcp.context7.com/mcp"]
        )

    # set the full stack engineer
    @agent
    def full_stack_engineer(self) -> Agent:
        return Agent(
            config=self.agents_config['full_stack_engineer'],
            verbose=True,
            tools=sandbox_tools
        )

    # set the test engineer
    @agent
    def test_engineer(self) -> Agent:
        return Agent(
            config=self.agents_config['test_engineer'],
            verbose=True,
            tools=sandbox_tools
        )

    # set the security engineer
    @agent
    def security_engineer(self) -> Agent:
        return Agent(
            config=self.agents_config['security_engineer'],
            verbose=True,
            tools=sandbox_tools
        )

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
            config=self.tasks_config['test_task'],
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
        )
