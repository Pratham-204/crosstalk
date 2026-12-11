// 04. Tier 2, the uploader hop: a risk signal, not a shared recording. How many clips of the split $eval have no
// tier 1 match in $train while their recording's uploader also uploaded a $train clip of the same class.
// $class_map is class_map.csv as a list of {dataset, class, mid}. A training clip is "of the same class" when its
// label, a comma-separated list of AudioSet MIDs, holds a whole MID the map gives for the eval clip's class.
// The rule is the recon count's (overlap-oracle, hop.py):
// - No tier 1 match is measured against $train only: no clip of a $train split is cut from the recording.
// - Each side uses the uploader its own dataset names (UPLOADED_BY.source). A benchmark whose dataset names no
//   uploader for any of its recordings (UrbanSound8K) takes the uploader any dataset names for the recording.
// - A clip whose class has no MID in the map, or whose recording has no such uploader, is never counted, so each
//   count is a floor. queries/checks/tier2-no-uploader.cypher counts the clips with no such uploader.
// The hop runs once per uploader and class, then comes back to that uploader's clips. One row:
// eval_items_affected (clips), eval_recordings, shared_uploaders. Joins only.
MATCH (se:Split {name: $eval})
OPTIONAL MATCH (se)<-[:IN_SPLIT]-(:Clip)-[:CUT_FROM]->(:Recording)-[own:UPLOADED_BY]->(:Uploader)
WHERE own.source = se.dataset
WITH se, count(own) AS own_edges
UNWIND $class_map AS m
MATCH (se)<-[:IN_SPLIT]-(c:Clip)-[:CUT_FROM]->(:Recording)-[a:UPLOADED_BY]->(u:Uploader)
WHERE m.dataset = se.dataset AND c.label = m.class AND (a.source = se.dataset OR own_edges = 0)
WITH DISTINCT se, own_edges, u, m.class AS class, m.mid AS mid
MATCH (u)<-[b:UPLOADED_BY]-(:Recording)<-[:CUT_FROM]-(t:Clip)-[:IN_SPLIT]->(st:Split)
WHERE st.name IN $train AND b.source = t.dataset AND mid IN split(t.label, ',')
WITH DISTINCT se, own_edges, u, class
MATCH (u)<-[a:UPLOADED_BY]-(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se)
WHERE e.label = class AND (a.source = se.dataset OR own_edges = 0)
OPTIONAL MATCH (r)<-[:CUT_FROM]-(f:Clip)-[:IN_SPLIT]->(sf:Split)
WHERE sf.name IN $train
WITH e, r, u, count(f) AS tier1
WHERE tier1 = 0
RETURN count(DISTINCT e) AS eval_items_affected, count(DISTINCT r) AS eval_recordings,
       count(DISTINCT u) AS shared_uploaders;
