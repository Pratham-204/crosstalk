// 01. Freesound matrix. For every training or validation split T and every column split E, how many clips of E
// share a source recording with a clip of T. One row per non-zero cell. Joins only.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.family = 'freesound' AND st.matrix_row = true AND se.matrix_col = true AND st.name <> se.name
RETURN st.name AS train_split, se.name AS eval_split, 'sound_id' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT r) AS shared_sources
ORDER BY train_split, eval_split;
