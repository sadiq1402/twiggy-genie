from twiggy_genie.genie.llm import ModelTurn, ToolCall


class ScriptedLLM:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.seen_tools: list[str] = []
        self.results: list = []

    def user(self, text):
        return ("user", text)

    def model(self, text):
        return ("model", text)

    def tool_results(self, results):
        self.results.extend(results)
        return ("tool", results)

    async def stream(self, system, history, tools):
        self.seen_tools = [t.name for t in tools]
        self.system = system
        step = self.steps.pop(0) if self.steps else "Anything else?"
        if isinstance(step, str):
            yield step
            yield ModelTurn(("model", step), [], 10, 5)
            return
        calls = [ToolCall(f"c{i}", name, args) for i, (name, args) in enumerate(step)]
        yield ModelTurn(("model", calls), calls, 10, 5)
