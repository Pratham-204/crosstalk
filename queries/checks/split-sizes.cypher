// The size of every split: all of its rows, counted before the core rule drops any clip from the store.
MATCH (s:Split)
RETURN s.name AS split, s.size AS size
ORDER BY split;
