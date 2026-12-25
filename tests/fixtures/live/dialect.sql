-- What server scripts use in their schemas, in one file. The dialect of the simulator and MariaDB must read it the same way.
CREATE TABLE IF NOT EXISTS `owners` (
  `id` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `license` VARCHAR(64) NOT NULL,
  `name` VARCHAR(100) DEFAULT 'no name',
  `cash` INT(11) NOT NULL DEFAULT '0',
  `bank` BIGINT NOT NULL DEFAULT 5000,
  `rate` DECIMAL(8,4) DEFAULT 1,
  `share` FLOAT DEFAULT 0.5,
  `meta` JSON DEFAULT NULL,
  `inventory` LONGTEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT '{}',
  `sex` ENUM('m','f') NOT NULL DEFAULT 'm',
  `flags` SET('a','b') DEFAULT 'a,b',
  `active` BOOLEAN NOT NULL DEFAULT TRUE,
  `born` DATE DEFAULT NULL,
  `seen` DATETIME DEFAULT NOW(),
  `made` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `changed` TIMESTAMP NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  `total` BIGINT GENERATED ALWAYS AS (`cash` + `bank`) STORED,
  `token` CHAR(36) DEFAULT (UUID()),
  `photo` MEDIUMBLOB,
  `tiny` TINYINT UNSIGNED DEFAULT 3,
  PRIMARY KEY (`id`),
  UNIQUE KEY `license` (`license`),
  KEY `name_cash` (`name`, `cash`),
  KEY `inventory` (`inventory`(50))
) ENGINE=InnoDB AUTO_INCREMENT=10 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE IF NOT EXISTS vehicles (
  plate VARCHAR(8) NOT NULL PRIMARY KEY,
  owner INT UNSIGNED,
  model INT NOT NULL,
  stored TINYINT(1) DEFAULT 1,
  props TEXT NULL,
  CONSTRAINT vehicles_owner FOREIGN KEY (owner) REFERENCES owners (id) ON DELETE CASCADE ON UPDATE CASCADE
);

CREATE TABLE IF NOT EXISTS members (
  owner_id INT UNSIGNED NOT NULL,
  gang VARCHAR(30) NOT NULL,
  grade SMALLINT NOT NULL DEFAULT 0,
  UNIQUE KEY one (owner_id, gang),
  FOREIGN KEY (owner_id) REFERENCES owners (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS log (id BIGINT AUTO_INCREMENT PRIMARY KEY, kind VARCHAR(20) UNIQUE, amount DOUBLE NOT NULL DEFAULT 0, at INT NOT NULL DEFAULT 0, INDEX (at));

ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS garage VARCHAR(40) NOT NULL DEFAULT 'legion', ADD INDEX IF NOT EXISTS garage (garage);
ALTER TABLE vehicles MODIFY COLUMN props LONGTEXT NULL;
ALTER TABLE owners ADD COLUMN IF NOT EXISTS phone VARCHAR(12) NULL AFTER name;

INSERT INTO owners (license, name) VALUES ('license:a', 'Ann'), ('license:b', 'Bo') ON DUPLICATE KEY UPDATE name = VALUES(name);
INSERT IGNORE INTO vehicles (plate, owner, model) VALUES ('ABC 123', 10, 970598228);
REPLACE INTO members (owner_id, gang, grade) VALUES (10, 'ballas', 2);
UPDATE owners SET cash = cash + 5 WHERE license = 'license:a';
DELETE FROM log WHERE at < 5;
