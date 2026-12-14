"""Run against PR #5 in an isolated checkout; optional on current main."""

import pytest

assignment = pytest.importorskip("edge_middleware.routine_assignment", reason="PR #5 has not merged")

from edge_middleware.models.ownership import RoutineClaimRef
from edge_middleware.models.task_lifecycle import TaskStatus
from edge_middleware.workloads.plan import generate, ready_tasks, synthetic_nodes, task_definitions


def test_generated_definitions_pass_real_assignment_and_execution_contract():
    plan = generate(synthetic_nodes(), source={"kind": "synthetic"})
    definitions = {task.task_id: task for task in task_definitions(plan)}
    engine = assignment.RoutineAssignmentEngine()
    ready = ready_tasks(plan, set())
    assert len(ready) == 1
    task = definitions[ready[0]]
    status, claim = engine.assign_initial(task, TaskStatus.CREATED,
                                          [assignment.LocalBid(task.task_id, "edge-a")])
    assert status is TaskStatus.ASSIGNED
    started = engine.start_execution(RoutineClaimRef(task.task_id, "edge-a", claim.claim_id))
    assert started.execution_id
    assert started.task_id == task.task_id
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING
