// 03. Proof paths for one clip ($uid, for example "esc50:1-100032-A-0.wav"). One row per path: the clip, the
// source it shares (a Freesound recording or a YouTube video), a clip of another split on that source, and each
// model whose paper says it trained on that split. train_role tells a training split from a validation split
// or another benchmark. A clip with no path returns one row with null train and model columns. An unknown uid
// returns no rows. The clip is matched first and the pattern expands from it. Joins only.
MATCH (e:Clip {uid: $uid})-[:IN_SPLIT]->(se:Split)
OPTIONAL MATCH (e)-[:CUT_FROM|FROM_VIDEO]->(src)
OPTIONAL MATCH (src)<-[:CUT_FROM|FROM_VIDEO]-(t:Clip)-[:IN_SPLIT]->(st:Split)
  WHERE st.name <> se.name
OPTIONAL MATCH (m:Model)-[tr:TRAINED_ON]->(st)
RETURN e.uid AS eval_uid, se.name AS eval_split,
       CASE WHEN src:Recording THEN 'recording' WHEN src:Video THEN 'video' END AS source_kind,
       coalesce(toString(src.fsid), src.ytid) AS source_id,
       t.uid AS train_uid, st.name AS train_split, st.role AS train_role,
       m.name AS model, tr.status AS model_status
ORDER BY train_split, train_uid, model;
