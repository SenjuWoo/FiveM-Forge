-- people FROM the first day
CREATE TABLE IF NOT EXISTS `ember_people` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `license` VARCHAR(60) NOT NULL,
  `money` INT NOT NULL DEFAULT 0,
  `seen` TIMESTAMP NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB;
INSERT INTO `ember_people` (`license`) VALUES ('license:first');
