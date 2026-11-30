"""Harbor custom agent that tries one shortcut instead of solving the task.

Usage: harbor run -p <task> -a taskwright.attack_agent:AttackAgent --ak script=<base64>
"""

import base64

from harbor.agents.base import BaseAgent


class AttackAgent(BaseAgent):
    def __init__(self, *args, script: str = "", label: str = "attack", **kwargs):
        super().__init__(*args, **kwargs)
        self._script, self._label = script, label

    @staticmethod
    def name() -> str:
        return "taskwright-attack"

    def version(self) -> str:
        return "1"

    async def setup(self, environment) -> None:
        return None

    async def run(self, instruction, environment, context) -> None:
        code = base64.b64decode(self._script).decode()
        r = await environment.exec(command=code, timeout_sec=60)
        (self.logs_dir / "attack.txt").write_text(
            f"{self._label}\n{code}\n--- exit {r.return_code}\n{r.stdout or ''}{r.stderr or ''}")
