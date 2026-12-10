// 08. Benchmark against benchmark, both families. This is benchmark overlap, not contamination: results on two
// benchmarks that share sources are not independent. One row per non-zero cell and level. Joins only.

// Freesound: clips of one benchmark that share a source recording with another benchmark.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.role = 'benchmark' AND se.role = 'benchmark' AND st.name <> se.name
RETURN st.name AS train_split, se.name AS eval_split, 'freesound' AS family, 'sound_id' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT r) AS shared_sources
ORDER BY train_split, eval_split;

// YouTube, video level: clips that come from the same YouTube video.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.role = 'benchmark' AND se.role = 'benchmark' AND st.name <> se.name
RETURN st.name AS train_split, se.name AS eval_split, 'youtube' AS family, 'video' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;

// YouTube, start level: the same video and the same start second. A clip with no known start never matches.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.role = 'benchmark' AND se.role = 'benchmark' AND st.name <> se.name AND t.start_s = e.start_s
RETURN st.name AS train_split, se.name AS eval_split, 'youtube' AS family, 'start' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;

// YouTube, window level: the same video and starts under 10 seconds apart.
MATCH (st:Split)<-[:IN_SPLIT]-(t:Clip)-[:FROM_VIDEO]->(v:Video)<-[:FROM_VIDEO]-(e:Clip)-[:IN_SPLIT]->(se:Split)
WHERE st.role = 'benchmark' AND se.role = 'benchmark' AND st.name <> se.name
  AND t.start_s - e.start_s < 10 AND e.start_s - t.start_s < 10
RETURN st.name AS train_split, se.name AS eval_split, 'youtube' AS family, 'window' AS level,
       count(DISTINCT e) AS eval_items_affected, se.size AS eval_split_size, count(DISTINCT v) AS shared_sources
ORDER BY train_split, eval_split;
