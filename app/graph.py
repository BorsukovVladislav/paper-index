"""Neo4j stores editable preferences. The OWL graph supplies adjacent topics."""
import os

from neo4j import GraphDatabase
from rdflib import Graph

from .engine import DATA, TOPICS

DEFAULTS = {"personal": {}, "science": {"nlp": 5, "ml": 3},
            "math": {"algebra": 4, "numerical": 5}}


def related_topics():
    graph = Graph().parse(DATA / "publications.ttl", format="turtle")
    related = {t: set() for t in TOPICS}
    for left, right in graph.query("""
        PREFIX ex: <https://example.org/publications#>
        SELECT DISTINCT ?left ?right WHERE {
          ?a ex:code ?left ; ex:relatedTo ?b .
          ?b ex:code ?right .
        }"""):
        related[str(left)].add(str(right))
        related[str(right)].add(str(left))
    return {t: sorted(values) for t, values in related.items()}


class Profiles:
    def __init__(self, papers, default):
        self.driver = GraphDatabase.driver(os.getenv("GRAPH_URI", "bolt://graph:7687"),
                                           auth=("neo4j", os.environ["GRAPH_PASSWORD"]),
                                           connection_timeout=4, max_transaction_retry_time=5)
        for label in ("Paper", "Topic", "Reader"):
            self.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (x:{label}) REQUIRE x.id IS UNIQUE")
        self.run("""UNWIND $rows AS row MERGE (p:Paper {id:row.id}) SET p.title=row.title
                    MERGE (t:Topic {id:row.topic}) MERGE (p)-[:HAS_TOPIC]->(t)""",
                 rows=[{k:p[k] for k in ("id","title","topic")} for p in papers])
        for name, weights in DEFAULTS.items():
            self.run("""MERGE (r:Reader {id:$name}) ON CREATE SET r.mode=$mode
                        WITH r WHERE r.initialized IS NULL SET r.initialized=true
                        WITH r UNWIND $items AS item MATCH (t:Topic {id:item.id})
                        MERGE (r)-[w:INTEREST]->(t) SET w.value=item.v""",
                     name=name, mode=default, items=[dict(id=k,v=v) for k,v in weights.items()])

    def run(self, query, **params):
        return self.driver.execute_query(query, parameters_=params, database_="neo4j").records

    def get(self, name):
        row = self.run("""MATCH (r:Reader {id:$name})
                      RETURN r.mode AS mode,
                      [(r)-[e:INTEREST]->(t:Topic) | [t.id,e.value]] AS weights,
                      [(r)-[e:RATED]->(p:Paper) | [p.id,e.value]] AS ratings,
                      [(r)-[:SAVED]->(p:Paper) | p.id] AS saved""", name=name)[0]
        return dict(mode=row["mode"], ratings=dict(row["ratings"]),
                    weights=dict(row["weights"]), saved=sorted(row["saved"]))

    def put(self, name, state):
        def replace(tx):
            tx.run("""MATCH (r:Reader {id:$name}) SET r.mode=$mode
                      WITH r OPTIONAL MATCH (r)-[e:INTEREST|RATED|SAVED]->() DELETE e""",
                   name=name, mode=state["mode"]).consume()
            for field, edge, label in [("weights","INTEREST","Topic"),
                                       ("ratings","RATED","Paper"),("saved","SAVED","Paper")]:
                values = state[field] if field != "saved" else dict.fromkeys(state[field],1)
                tx.run(f"""MATCH (r:Reader {{id:$name}}) UNWIND $items AS item
                           MATCH (n:{label} {{id:item.id}})
                           MERGE (r)-[e:{edge}]->(n) SET e.value=item.v""",
                       name=name, items=[dict(id=k,v=v) for k,v in values.items() if v]).consume()
        with self.driver.session(database="neo4j") as session:
            session.execute_write(replace)
