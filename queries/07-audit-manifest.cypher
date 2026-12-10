// 07. Audit manifest. Which clips of the split $eval share a source with a clip of any split named in $train.
// $clip_ids narrows the audit to a list of clip uids; null audits the whole split. One row per affected clip,
// shared source and training split, so the number of affected clips is the number of distinct eval_uid. No row
// means nothing is affected. A split is never audited against itself. Joins only.
MATCH (se:Split {name: $eval})<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(t:Clip)-[:IN_SPLIT]->(st:Split)
WHERE st.name IN $train AND st.name <> se.name AND ($clip_ids IS NULL OR e.uid IN $clip_ids)
RETURN DISTINCT e.uid AS eval_uid, 'recording' AS source_kind, toString(r.fsid) AS source_id, st.name AS train_split
UNION ALL
MATCH (se:Split {name: $eval})<-[:IN_SPLIT]-(e:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(t:Clip)-[:IN_SPLIT]->(st:Split)
WHERE st.name IN $train AND st.name <> se.name AND ($clip_ids IS NULL OR e.uid IN $clip_ids)
RETURN DISTINCT e.uid AS eval_uid, 'video' AS source_kind, v.ytid AS source_id, st.name AS train_split;
