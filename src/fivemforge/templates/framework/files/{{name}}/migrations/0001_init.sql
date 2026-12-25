-- Never edit a migration that ran on a live server: add the next number, and its name in server/migrate.lua.
-- MySQL and MariaDB cannot roll back CREATE and ALTER. The core remembers each statement that is done and goes on at the
-- one that failed. The server can still die in between, so a statement should survive a second run.

CREATE TABLE IF NOT EXISTS {{ident}}_users (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    active_character_id INT UNSIGNED NULL COMMENT 'who the player was when the resource stopped',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_identifiers (
    identifier VARCHAR(60) NOT NULL PRIMARY KEY COMMENT 'license2:, license: or fivem:',
    user_id INT UNSIGNED NOT NULL,
    added_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_{{ident}}_identifiers_user FOREIGN KEY (user_id) REFERENCES {{ident}}_users (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_characters (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    public_id CHAR(8) NOT NULL UNIQUE COMMENT 'the id other players may see',
    user_id INT UNSIGNED NOT NULL,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    birth_date DATE NOT NULL,
    gender VARCHAR(10) NOT NULL,
    x FLOAT NULL,
    y FLOAT NULL,
    z FLOAT NULL,
    heading FLOAT NULL,
    statuses TEXT NULL,
    metadata LONGTEXT NULL,
    inventory LONGTEXT NULL COMMENT 'written by ox_inventory',
    last_played TIMESTAMP NULL,
    deleted_at TIMESTAMP NULL,
    CONSTRAINT fk_{{ident}}_characters_user FOREIGN KEY (user_id) REFERENCES {{ident}}_users (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_character_groups (
    character_id INT UNSIGNED NOT NULL,
    group_name VARCHAR(50) NOT NULL,
    grade TINYINT UNSIGNED NOT NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (character_id, group_name),
    KEY idx_{{ident}}_group (group_name, grade),
    CONSTRAINT fk_{{ident}}_groups_character FOREIGN KEY (character_id) REFERENCES {{ident}}_characters (id) ON DELETE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_accounts (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    character_id INT UNSIGNED NULL,
    group_name VARCHAR(50) NULL,
    kind VARCHAR(20) NOT NULL,
    balance BIGINT NOT NULL DEFAULT 0,
    UNIQUE KEY uq_{{ident}}_character_kind (character_id, kind),
    UNIQUE KEY uq_{{ident}}_group_kind (group_name, kind),
    CONSTRAINT chk_{{ident}}_balance CHECK (balance >= 0),
    CONSTRAINT fk_{{ident}}_accounts_character FOREIGN KEY (character_id) REFERENCES {{ident}}_characters (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_ledger (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    request_id VARCHAR(64) NULL UNIQUE COMMENT 'the same request never runs twice',
    from_id INT UNSIGNED NULL COMMENT 'NULL = new money',
    to_id INT UNSIGNED NULL COMMENT 'NULL = money that left the game',
    amount INT UNSIGNED NOT NULL,
    reason VARCHAR(100) NOT NULL,
    resource VARCHAR(100) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_{{ident}}_ledger_from (from_id, created_at),
    KEY idx_{{ident}}_ledger_to (to_id, created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE IF NOT EXISTS {{ident}}_vehicles (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    plate VARCHAR(8) NOT NULL UNIQUE,
    character_id INT UNSIGNED NULL,
    group_name VARCHAR(50) NULL,
    model VARCHAR(50) NOT NULL,
    type VARCHAR(20) NOT NULL DEFAULT 'automobile',
    garage VARCHAR(50) NOT NULL COMMENT 'where it is, or where it belongs while it is out',
    props LONGTEXT NULL,
    trunk LONGTEXT NULL COMMENT 'written by ox_inventory',
    glovebox LONGTEXT NULL COMMENT 'written by ox_inventory',
    KEY idx_{{ident}}_vehicles_owner (character_id, garage),
    KEY idx_{{ident}}_vehicles_group (group_name, garage),
    CONSTRAINT fk_{{ident}}_vehicles_character FOREIGN KEY (character_id) REFERENCES {{ident}}_characters (id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
