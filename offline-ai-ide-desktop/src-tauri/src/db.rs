use rusqlite::{params, Connection};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;
use std::sync::Mutex;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AppConfig {
    pub first_launch_completed: bool,
    pub launch_count: i64,
    pub last_screen: String,
    pub theme: String,
    pub sidebar_collapsed: bool,
    pub window_width: i64,
    pub window_height: i64,
    pub db_path: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppInfo {
    pub name: String,
    pub version: String,
    pub db_path: String,
    pub storage_engine: String,
}

pub struct ConfigDatabase {
    db_path: PathBuf,
    conn: Mutex<Connection>,
}

impl ConfigDatabase {
    pub fn open(app_data_dir: PathBuf) -> Result<Self, String> {
        fs::create_dir_all(&app_data_dir).map_err(|e| format!("Failed to create app data dir: {e}"))?;
        let db_path = app_data_dir.join("offline_ai_ide_config.db");
        let conn = Connection::open(&db_path).map_err(|e| format!("Failed to open SQLite DB: {e}"))?;

        conn.execute_batch(
            "PRAGMA journal_mode = WAL;
             PRAGMA foreign_keys = ON;
             PRAGMA busy_timeout = 5000;
             CREATE TABLE IF NOT EXISTS app_config (
                 key TEXT PRIMARY KEY,
                 value TEXT NOT NULL,
                 updated_at TEXT NOT NULL DEFAULT (datetime('now'))
             );",
        )
        .map_err(|e| format!("Failed to initialize SQLite schema: {e}"))?;

        // Seed defaults idempotently.
        let defaults = [
            ("first_launch_completed", "false"),
            ("launch_count", "0"),
            ("last_screen", "welcome"),
            ("theme", "dark"),
            ("sidebar_collapsed", "false"),
            ("window_width", "1440"),
            ("window_height", "900"),
        ];
        for (k, v) in defaults {
            conn.execute(
                "INSERT OR IGNORE INTO app_config (key, value) VALUES (?1, ?2)",
                params![k, v],
            )
            .map_err(|e| format!("Failed to seed default config '{k}': {e}"))?;
        }

        // Increment launch_count on every real app startup.
        let current_count: i64 = conn
            .query_row(
                "SELECT value FROM app_config WHERE key = 'launch_count'",
                [],
                |row| row.get::<_, String>(0),
            )
            .ok()
            .and_then(|s| s.parse().ok())
            .unwrap_or(0);

        conn.execute(
            "INSERT INTO app_config (key, value, updated_at) VALUES ('launch_count', ?1, datetime('now'))
             ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')",
            params![(current_count + 1).to_string()],
        )
        .map_err(|e| format!("Failed to update launch_count: {e}"))?;

        Ok(Self {
            db_path,
            conn: Mutex::new(conn),
        })
    }

    pub fn db_path_string(&self) -> String {
        self.db_path.display().to_string()
    }

    pub fn get_config(&self) -> Result<AppConfig, String> {
        let map = self.get_all_raw()?;
        Ok(AppConfig {
            first_launch_completed: map
                .get("first_launch_completed")
                .map(|v| v == "true")
                .unwrap_or(false),
            launch_count: map
                .get("launch_count")
                .and_then(|v| v.parse().ok())
                .unwrap_or(1),
            last_screen: map
                .get("last_screen")
                .cloned()
                .unwrap_or_else(|| "welcome".to_string()),
            theme: map
                .get("theme")
                .cloned()
                .unwrap_or_else(|| "dark".to_string()),
            sidebar_collapsed: map
                .get("sidebar_collapsed")
                .map(|v| v == "true")
                .unwrap_or(false),
            window_width: map
                .get("window_width")
                .and_then(|v| v.parse().ok())
                .unwrap_or(1440),
            window_height: map
                .get("window_height")
                .and_then(|v| v.parse().ok())
                .unwrap_or(900),
            db_path: self.db_path_string(),
        })
    }

    pub fn get_all_raw(&self) -> Result<BTreeMap<String, String>, String> {
        let conn = self.conn.lock().map_err(|_| "Config database lock poisoned".to_string())?;
        let mut stmt = conn
            .prepare("SELECT key, value FROM app_config ORDER BY key ASC")
            .map_err(|e| e.to_string())?;
        let rows = stmt
            .query_map([], |row| Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?)))
            .map_err(|e| e.to_string())?;

        let mut map = BTreeMap::new();
        for item in rows {
            let (k, v) = item.map_err(|e| e.to_string())?;
            map.insert(k, v);
        }
        Ok(map)
    }

    pub fn set_value(&self, key: &str, value: &str) -> Result<AppConfig, String> {
        let allowed = [
            "first_launch_completed",
            "last_screen",
            "theme",
            "sidebar_collapsed",
            "window_width",
            "window_height",
        ];
        if !allowed.contains(&key) {
            return Err(format!("Unknown or read-only configuration key: '{key}'"));
        }
        {
            let conn = self.conn.lock().map_err(|_| "Config database lock poisoned".to_string())?;
            conn.execute(
                "INSERT INTO app_config (key, value, updated_at) VALUES (?1, ?2, datetime('now'))
                 ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = datetime('now')",
                params![key, value],
            )
            .map_err(|e| format!("Failed to persist config '{key}': {e}"))?;
        }
        self.get_config()
    }

    pub fn complete_setup(&self) -> Result<AppConfig, String> {
        {
            let conn = self.conn.lock().map_err(|_| "Config database lock poisoned".to_string())?;
            conn.execute(
                "INSERT INTO app_config (key, value, updated_at) VALUES ('first_launch_completed', 'true', datetime('now'))
                 ON CONFLICT(key) DO UPDATE SET value = 'true', updated_at = datetime('now')",
                [],
            )
            .map_err(|e| e.to_string())?;
            conn.execute(
                "INSERT INTO app_config (key, value, updated_at) VALUES ('last_screen', 'ide', datetime('now'))
                 ON CONFLICT(key) DO UPDATE SET value = 'ide', updated_at = datetime('now')",
                [],
            )
            .map_err(|e| e.to_string())?;
        }
        self.get_config()
    }

    pub fn reset_setup(&self) -> Result<AppConfig, String> {
        {
            let conn = self.conn.lock().map_err(|_| "Config database lock poisoned".to_string())?;
            conn.execute(
                "INSERT INTO app_config (key, value, updated_at) VALUES ('first_launch_completed', 'false', datetime('now'))
                 ON CONFLICT(key) DO UPDATE SET value = 'false', updated_at = datetime('now')",
                [],
            )
            .map_err(|e| e.to_string())?;
            conn.execute(
                "INSERT INTO app_config (key, value, updated_at) VALUES ('last_screen', 'welcome', datetime('now'))
                 ON CONFLICT(key) DO UPDATE SET value = 'welcome', updated_at = datetime('now')",
                [],
            )
            .map_err(|e| e.to_string())?;
        }
        self.get_config()
    }
}
