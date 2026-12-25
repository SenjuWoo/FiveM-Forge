CREATE TABLE a (id INT PRIMARY KEY, n INT,); -- ! SQL syntax
CREATE TABLE a (id INT,, n INT); -- ! SQL syntax
CREATE TABLE a (id INT PRIMARY KEY n INT); -- ! SQL syntax
CREATE TABLE a (id INT, n INT; -- ! SQL syntax
CREATE TABLE a (id INT, n VARCHAR); -- ! SQL syntax
CREATE TABLE a (id INT, key VARCHAR(5)); -- ! SQL syntax
CREATE TABLE a (id INT, condition INT); -- ! SQL syntax
CREATE TABLE a (id INT, rank INT, name VARCHAR(20), type INT, status INT, date DATE, value INT, data TEXT, level INT, position TEXT, count INT, user INT, action INT);
CREATE TABLE a (id INTT); -- ! Unknown data type: 'INTT'
CREATE TABLE a (id INT, KEY x (nope)); -- ! Key column 'nope' doesn't exist in table
CREATE TABLE a (id INT PRIMARY KEY, n INT PRIMARY KEY); -- ! Multiple primary key defined
CREATE TABLE a (id INT AUTO_INCREMENT, n INT); -- ! there can be only one auto column and it must be defined as a key
CREATE TABLE a (n INT, id INT AUTO_INCREMENT, KEY x (n, id)); -- ! there can be only one auto column and it must be defined as a key
CREATE TABLE a (id VARCHAR(5) AUTO_INCREMENT PRIMARY KEY); -- ! Incorrect column specifier for column 'id'
CREATE TABLE a (id INT, KEY x (id), KEY x (id)); -- ! Duplicate key name 'x'
CREATE TABLE a (n INT UNIQUE, KEY (n), KEY z (n));
CREATE TABLE a (n INT DEFAULT 'abc'); -- ! Invalid default value for 'n'
CREATE TABLE a (n INT DEFAULT ''); -- ! Invalid default value for 'n'
CREATE TABLE a (n BOOLEAN DEFAULT 'false'); -- ! Invalid default value for 'n'
CREATE TABLE a (n BOOLEAN DEFAULT FALSE, m TINYINT(1) NOT NULL DEFAULT 1, o INT DEFAULT '-5');
CREATE TABLE a (n TINYINT DEFAULT 300); -- ! Invalid default value for 'n'
CREATE TABLE a (n INT UNSIGNED DEFAULT -1); -- ! Invalid default value for 'n'
CREATE TABLE a (n VARCHAR(3) DEFAULT 'abcdef'); -- ! Invalid default value for 'n'
CREATE TABLE a (n INT NOT NULL DEFAULT NULL); -- ! Invalid default value for 'n'
CREATE TABLE a (n ENUM('a','b') DEFAULT 'c'); -- ! Invalid default value for 'n'
CREATE TABLE a (n VARCHAR(20) DEFAULT hello); -- ! Unknown column 'hello' in 'DEFAULT'
CREATE TABLE a (n DATETIME DEFAULT 'x'); -- ! Invalid default value for 'n'
CREATE TABLE a (n DATE DEFAULT CURRENT_TIMESTAMP, t TEXT DEFAULT 'x', l LONGTEXT NOT NULL DEFAULT '[]' CHECK (json_valid(l)));
CREATE TABLE a (t TEXT PRIMARY KEY); -- ! used in key specification without a key length
CREATE TABLE a (t TEXT, s TINYTEXT, j JSON, v VARCHAR(2000), KEY t (t), KEY s (s), KEY j (j), KEY v (v), UNIQUE u (t), KEY p (t(20)), FULLTEXT KEY f (t));
CREATE TABLE a (n VARCHAR(769) PRIMARY KEY); -- ! max key length is 3072 bytes
CREATE TABLE a (n VARCHAR(500), m VARCHAR(500), KEY n (n, m)); -- ! max key length is 3072 bytes
CREATE TABLE a (n VARCHAR(500), m VARCHAR(500), UNIQUE KEY n (n, m));
CREATE TABLE a (n VARCHAR(3000) PRIMARY KEY) CHARSET=latin1;
CREATE TABLE a (n VARCHAR(30000)); -- ! Column length too big for column 'n' (max = 16383)
CREATE TABLE a (n VARCHAR(10000), m VARCHAR(10000)); -- ! Row size too large
CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id)); -- ! errno: 150
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id INT UNSIGNED, FOREIGN KEY (id) REFERENCES b (id)); -- ! errno: 150
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id VARCHAR(50), FOREIGN KEY (id) REFERENCES b (id)); -- ! errno: 150
CREATE TABLE b (id VARCHAR(5) PRIMARY KEY) COLLATE utf8mb4_unicode_ci; CREATE TABLE a (id VARCHAR(5), FOREIGN KEY (id) REFERENCES b (id)) COLLATE utf8mb4_general_ci; -- ! errno: 150
CREATE TABLE b (id VARCHAR(5) PRIMARY KEY); CREATE TABLE a (id VARCHAR(60), FOREIGN KEY (id) REFERENCES b (id));
CREATE TABLE b (id INT, n INT, KEY z (id, n)); CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (n)); -- ! errno: 150
CREATE TABLE b (id INT, n INT, KEY z (id, n)); CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id));
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id INT NOT NULL, FOREIGN KEY (id) REFERENCES b (id) ON DELETE SET NULL); -- ! errno: 150
CREATE TABLE a (id INT, parent INT, PRIMARY KEY (id), FOREIGN KEY (parent) REFERENCES a (id));
SET FOREIGN_KEY_CHECKS=0; CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id)); INSERT INTO a VALUES (5); SET FOREIGN_KEY_CHECKS=1; CREATE TABLE b (id INT PRIMARY KEY);
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id)); DROP TABLE b; -- ! a foreign key constraint fails
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id)); TRUNCATE TABLE b; -- ! Cannot truncate a table referenced in a foreign key constraint
CREATE TABLE b (id INT PRIMARY KEY); CREATE TABLE a (id INT, FOREIGN KEY (id) REFERENCES b (id)); ALTER TABLE b MODIFY id BIGINT; -- ! Cannot change column 'id'
CREATE TABLE a (id INT PRIMARY KEY); ALTER TABLE a MODIFY id INT PRIMARY KEY; -- ! Multiple primary key defined
CREATE TABLE a (id INT NOT NULL, n INT); ALTER TABLE a ADD PRIMARY KEY (id); ALTER TABLE a MODIFY id INT NOT NULL AUTO_INCREMENT; ALTER TABLE a ADD COLUMN x VARCHAR(9) UNIQUE AFTER id;
CREATE TABLE a (id INT, KEY q (id)); ALTER TABLE a ADD KEY q (id); -- ! Duplicate key name 'q'
CREATE TABLE a (id INT, n INT); INSERT INTO a (id, n) VALUES (1, 2),; -- ! SQL syntax
CREATE TABLE a (id INT, n INT); INSERT INTO a (id, n) VALUES (1, 2) (3, 4); -- ! SQL syntax
CREATE TABLE a (id INT, n INT); INSERT INTO a (id n) VALUES (1, 2); -- ! SQL syntax
CREATE TABLE a (id INT, n INT); INSERT INTO a (id, n) VALUES (1, 2), (3); -- ! Column count doesn't match value count at row 2
CREATE TABLE a (id INT, n INT); INSERT INTO a (id, id) VALUES (1, 2); -- ! Column 'id' specified twice
CREATE TABLE a (id INT, `key` INT); INSERT INTO a (id, key) VALUES (1, 2); -- ! SQL syntax
CREATE TABLE a (id INT, `key` INT); UPDATE a SET key = 1; -- ! SQL syntax
CREATE TABLE a (id INT, `key` INT); SELECT key FROM a; -- ! SQL syntax
CREATE TABLE a (id INT, `key` INT); UPDATE a SET a.key = 1 WHERE a.key = 2;
CREATE TABLE a (id INT KEY, n INT, KEY k (n)); INSERT INTO a (id, n) VALUES (1, 1) ON DUPLICATE KEY UPDATE n = n + 1; SELECT * FROM a FORCE INDEX (k) WHERE n = 1;
CREATE TABLE a (d DATE); INSERT INTO a VALUES ('2024-02-29'), ('0000-00-00'); INSERT INTO a VALUES ('2024-02-30'); -- ! Incorrect date
CREATE TABLE a (d DATETIME); INSERT INTO a VALUES ('2024-01-01 23:59:59'); INSERT INTO a VALUES ('2024-01-01 25:00:00'); -- ! Incorrect datetime value
CREATE TABLE a (id INT); SET @q = 'ALTER TABLE a ADD n INT'; PREPARE s FROM @q; DEALLOCATE PREPARE s;
CREATE TABLE a (d DATETIME); INSERT INTO a VALUES (20240101), ('20240101'), ('20240101101500'), ('2024-1-1 5:3:2'), ('2024-01-01T10:00:00'), ('2024-01-01 10:00:00.123');
CREATE TABLE a (d DATETIME); INSERT INTO a VALUES (1712011200); -- ! Incorrect datetime value
CREATE TABLE a (d TIMESTAMP NULL); INSERT INTO a VALUES (1735000000); -- ! Incorrect datetime value
