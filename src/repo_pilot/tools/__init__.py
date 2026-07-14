"""Agent 工具：网络搜索等。

注意：勿在此 `from .web_search import web_search`，会遮蔽子模块
`repo_pilot.tools.web_search`，导致 `import repo_pilot.tools.web_search` 拿到函数。
"""

from repo_pilot.tools.web_search import local_rag_sufficient

__all__ = ["local_rag_sufficient"]
