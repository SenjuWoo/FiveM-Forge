-- a schema with the shapes real scripts use
CREATE TABLE IF NOT EXISTS `bank_accounts` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `owner` varchar(20) NOT NULL,
  `balance` int(11) unsigned NOT NULL DEFAULT 0,
  `label` varchar(50) DEFAULT NULL,
  `frozen` tinyint(1) NOT NULL DEFAULT '0',
  `rate` decimal(5,2) NOT NULL DEFAULT 1.50,
  `kind` enum('personal','shared') NOT NULL DEFAULT 'personal',
  `data` longtext DEFAULT '{}' CHECK (json_valid(`data`)),
  `created` timestamp NOT NULL DEFAULT current_timestamp(),
  `touched` datetime DEFAULT NULL ON UPDATE current_timestamp(),
  PRIMARY KEY (`owner`,`kind`) USING BTREE,
  KEY `id` (`id`),
  KEY `label` (`label`(20))
) ENGINE=InnoDB AUTO_INCREMENT=100 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE IF NOT EXISTS `bank_log` (
  `id` INT AUTO_INCREMENT PRIMARY KEY,
  `account` INT NOT NULL,
  `amount` INT NOT NULL,
  `at` BIGINT,
  CONSTRAINT `fk_account` FOREIGN KEY (`account`) REFERENCES `bank_accounts` (`id`) ON DELETE CASCADE
);
INSERT INTO `bank_accounts` (`owner`, `balance`, `label`) VALUES ('seed', 5, 'it''s "seeded" \'ok\'; yes');
