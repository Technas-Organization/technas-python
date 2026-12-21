"""ctx.db.graph (0.43.0) : un graphe par bot ; en essai, en mémoire avec les bornes de Technas."""
import pytest

from technas.bot import Bot
from technas.db import Graph, MemoryDatabase, Node, QueryError


def test_the_graph_of_a_bot_in_memory():
    g = MemoryDatabase().graph
    assert g.merge_node("Student", "ama", level="B1")["level"] == "B1"
    for _ in range(3):
        edge = g.merge_edge(("Student", "ama"), "REVISED", ("Word", "breakfast"), inc={"times": 1})
    assert edge["props"] == {"times": 3}
    for a, b in (("ama", "kofi"), ("kofi", "yao"), ("ama", "akos")):
        g.merge_edge(("Student", a), "KNOWS", ("Student", b))
    friends = g.neighbors(("Student", "ama"), "KNOWS", depth=2)
    assert [(n.key, n.depth) for n in friends] == [("akos", 1), ("kofi", 1), ("yao", 2)]
    path = g.shortest_path(("Student", "ama"), ("Student", "yao"))
    assert [n.key for n in path] == ["ama", "kofi", "yao"] and path.edges == ["KNOWS", "KNOWS"]
    assert g.shortest_path(("Student", "yao"), ("Student", "ama")) is None
    assert g.nodes("Student", {"level": "B1"}) == [Node("Student", "ama")]
    assert g.delete_node("Student", "kofi") == 1 and g.shortest_path(("Student", "ama"), ("Student", "yao")) is None
    assert g.count()["edges"] == 2


def test_the_bounds_hold_in_tests_too():
    g = MemoryDatabase().graph
    with pytest.raises(QueryError):
        g.neighbors(("A", "x"), depth=7)
    with pytest.raises(QueryError):
        g.merge_node("1abc", "x")


def test_a_handler_uses_ctx_db_graph():
    bot = Bot("graph_test")

    @bot.on_message
    def answer(message, ctx):
        ctx.db.graph.merge_edge(("Person", "me"), "LIKES", ("Fruit", message.text))
        return ", ".join(n.key for n in ctx.db.graph.neighbors(("Person", "me"), "LIKES"))

    bot.test_message("mango")
    assert "mango, papaya" in str(bot.test_message("papaya").reply)


def test_without_access_it_says_why():
    from technas.db import DatabaseNotAvailable
    with pytest.raises(DatabaseNotAvailable):
        Graph(None).count()
