// Tier 2's blind spot. Of the clips of the split $eval with no tier 1 match in $train (eval_items_no_tier1), how
// many sit on a recording with no uploader query 04 can use (eval_items_no_uploader): the eval dataset's own
// UPLOADED_BY edge, or any dataset's edge when the eval dataset names no uploader at all. The hop cannot check
// those clips, so query 04's counts are floors. One row. Joins only.
MATCH (se:Split {name: $eval})
OPTIONAL MATCH (se)<-[:IN_SPLIT]-(:Clip)-[:CUT_FROM]->(:Recording)-[own:UPLOADED_BY]->(:Uploader)
WHERE own.source = se.dataset
WITH se, count(own) AS own_edges
MATCH (se)<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(r:Recording)
OPTIONAL MATCH (r)<-[:CUT_FROM]-(f:Clip)-[:IN_SPLIT]->(sf:Split)
WHERE sf.name IN $train
WITH se, own_edges, e, r, count(f) AS tier1
WHERE tier1 = 0
OPTIONAL MATCH (r)-[a:UPLOADED_BY]->(u:Uploader)
WHERE a.source = se.dataset OR own_edges = 0
WITH e, count(u) AS uploaders
RETURN count(e) AS eval_items_no_tier1,
       coalesce(sum(CASE WHEN uploaders = 0 THEN 1 ELSE 0 END), 0) AS eval_items_no_uploader;
