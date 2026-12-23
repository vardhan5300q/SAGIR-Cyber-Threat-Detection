from backend.agentic.graph_investigation import _canonical_path_key
from backend.models.graph_investigation_schemas import GraphRelationship


def make_relationship(source, target, rel_type="TARGETS", properties=None):
    return GraphRelationship(
        source_node_id=source,
        target_node_id=target,
        relationship_type=rel_type,
        properties=properties or {},
    )


def test_same_edges_in_different_order_have_same_key():
    first = [
        make_relationship("A", "B", "TARGETS"),
        make_relationship("B", "C", "HAS_LOG"),
    ]

    second = [
        make_relationship("B", "C", "HAS_LOG"),
        make_relationship("A", "B", "TARGETS"),
    ]

    first_key = _canonical_path_key(["A", "B", "C"], first)
    second_key = _canonical_path_key(["C", "B", "A"], second)

    assert first_key == second_key


def test_different_relationship_direction_is_not_merged():
    first = [
        make_relationship("A", "B", "TARGETS"),
    ]

    second = [
        make_relationship("B", "A", "TARGETS"),
    ]

    assert _canonical_path_key(["A", "B"], first) != (
        _canonical_path_key(["A", "B"], second)
    )


def test_different_relationship_types_are_not_merged():
    first = [make_relationship("A", "B", "TARGETS")]
    second = [make_relationship("A", "B", "LOGGED_FROM")]

    assert _canonical_path_key(["A", "B"], first) != (
        _canonical_path_key(["A", "B"], second)
    )


def test_different_relationship_properties_are_not_merged():
    first = [
        make_relationship("A", "B", properties={"id": "edge-1"})
    ]
    second = [
        make_relationship("A", "B", properties={"id": "edge-2"})
    ]

    assert _canonical_path_key(["A", "B"], first) != (
        _canonical_path_key(["A", "B"], second)
    )


def test_different_nodes_are_not_merged():
    first = [make_relationship("A", "B")]
    second = [make_relationship("A", "C")]

    assert _canonical_path_key(["A", "B"], first) != (
        _canonical_path_key(["A", "C"], second)
    )