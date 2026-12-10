// 09. Fold overlap. ESC-50 and UrbanSound8K are scored by cross-validation over folds. A clip is affected when
// its source recording also has a clip in a different fold of the same benchmark, because a model then trains on
// one piece of a recording and is tested on another. train_split uses the answer key's name. Joins only.
MATCH (s:Split)<-[:IN_SPLIT]-(e:Clip)-[:CUT_FROM]->(r:Recording)<-[:CUT_FROM]-(o:Clip)-[:IN_SPLIT]->(s)
WHERE e.fold <> o.fold
RETURN s.name + ' (other folds)' AS train_split, s.name AS eval_split, 'sound_id' AS level,
       count(DISTINCT e) AS eval_items_affected, s.size AS eval_split_size, count(DISTINCT r) AS shared_sources
ORDER BY eval_split;
