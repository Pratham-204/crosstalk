// 02. YouTube matrix. For every training split T and every column split E, how many clips of E come from a
// video that T also has a clip of. Three levels, one statement each. One row per non-zero cell. Joins only.

// Video level: the same YouTube video.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.family = 'youtube' AND st.matrix_row = true AND se.matrix_col = true AND st.name <> se.name
RETURN st.name AS train_split, se.name AS eval_split, 'video' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;

// Start level: the same video and the same start second. A clip with no known start never matches.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.family = 'youtube' AND st.matrix_row = true AND se.matrix_col = true AND st.name <> se.name
  AND t.start_s = e.start_s
RETURN st.name AS train_split, se.name AS eval_split, 'start' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;

// Window level: the same video and starts under 10 seconds apart, so two 10-second clips share audio.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.family = 'youtube' AND st.matrix_row = true AND se.matrix_col = true AND st.name <> se.name
  AND t.start_s - e.start_s < 10 AND e.start_s - t.start_s < 10
RETURN st.name AS train_split, se.name AS eval_split, 'window' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;
