"""AIVA Phase 4 - Context Assembler Engine.

Formats retrieved memories, active project state, and explicit user preferences
into compact, bounded prompt injection blocks for conversational engines,
agent runtimes, and distributed swarm orchestrators.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from packages.memory.models import MemoryCategory
from packages.memory.retrieval import IntelligentMemoryRetriever, RetrievalReceipt, ScoredMemory

logger = logging.getLogger("ContextAssembler")


class ContextAssembler:
    """Assembles structured, bounded, non-polluting prompt context blocks."""

    def __init__(self, retriever: IntelligentMemoryRetriever, max_chars_default: int = 2500):
        self.retriever = retriever
        self.max_chars_default = max_chars_default

    def assemble_prompt_context(
        self,
        query: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
        max_items: int = 5,
        max_chars: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Retrieves and formats memory context into structured text blocks and metadata."""
        chars_limit = max_chars or self.max_chars_default
        receipt = self.retriever.retrieve_context(
            query=query,
            project_id=project_id,
            task_type=task_type,
            max_budget=max_items,
        )

        if not receipt.memories:
            return {
                "context_text": "",
                "injected": False,
                "receipt": receipt.to_dict(),
                "sections": {},
            }

        # Group by category
        grouped: Dict[str, List[Dict[str, Any]]] = {
            "preferences": [],
            "project": [],
            "workflow": [],
            "lessons": [],
            "other": [],
        }

        for m in receipt.memories:
            cat = m.get("category")
            if cat == MemoryCategory.EXPLICIT_PREFERENCE.value:
                grouped["preferences"].append(m)
            elif cat == MemoryCategory.PROJECT_CONTEXT.value:
                grouped["project"].append(m)
            elif cat == MemoryCategory.WORKFLOW_PATTERN.value:
                grouped["workflow"].append(m)
            elif cat == MemoryCategory.TASK_HISTORY.value:
                grouped["lessons"].append(m)
            else:
                grouped["other"].append(m)

        lines: List[str] = ["[AIVA PERSISTENT CONTEXT]"]

        # 1. Preferences
        if grouped["preferences"]:
            lines.append("## Explicit User Preferences:")
            for p in grouped["preferences"]:
                c = p.get("content")
                if isinstance(c, dict):
                    desc = c.get("preference") or c.get("preferred") or str(c)
                else:
                    desc = str(c)
                lines.append(f"- {p.get('key')}: {desc}")

        # 2. Project Continuity
        if grouped["project"]:
            lines.append("## Project Context & Continuity:")
            for pr in grouped["project"]:
                c = pr.get("content")
                if isinstance(c, dict):
                    desc = f"Goals: {c.get('goals', '')}; Arch: {c.get('architecture', '')}; Decisions: {c.get('decisions', '')}"
                else:
                    desc = str(c)
                lines.append(f"- [{pr.get('key')}]: {desc}")

        # 3. Workflow Patterns
        if grouped["workflow"]:
            lines.append("## Relevant Workflow Patterns:")
            for w in grouped["workflow"]:
                c = w.get("content")
                if isinstance(c, dict):
                    steps = c.get("steps") or c.get("procedure") or str(c)
                else:
                    steps = str(c)
                lines.append(f"- {w.get('key')}: {steps}")

        # 4. Task History Lessons
        if grouped["lessons"]:
            lines.append("## Historical Task Lessons & Mitigations:")
            for l_item in grouped["lessons"]:
                c = l_item.get("content")
                if isinstance(c, dict):
                    lesson = c.get("lesson") or c.get("verification") or str(c)
                else:
                    lesson = str(c)
                lines.append(f"- {l_item.get('key')}: {lesson}")

        context_text = "\n".join(lines)

        # Enforce character budget bound
        if len(context_text) > chars_limit:
            context_text = context_text[:chars_limit - 30] + "\n...[context bounded]"

        return {
            "context_text": context_text,
            "injected": True,
            "receipt": receipt.to_dict(),
            "sections": {k: len(v) for k, v in grouped.items() if v},
        }

    def assemble_for_task_planning(
        self,
        task_description: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
    ) -> str:
        """Assembles context specifically targeted for agent planning and swarm DAG generation."""
        res = self.assemble_prompt_context(
            query=task_description,
            project_id=project_id,
            task_type=task_type,
            max_items=6,
        )
        return res["context_text"]
