// A real SQLite for the tests, with the few methods of expo-sqlite that storage.ts uses.
export function openTestDatabase() {
  const { DatabaseSync } = jest.requireActual('node:sqlite');
  const db = new DatabaseSync(':memory:');
  return {
    execSync: (sql: string) => db.exec(sql),
    getFirstSync: (sql: string, ...params: unknown[]) => db.prepare(sql).get(...params) ?? null,
    getAllSync: (sql: string, ...params: unknown[]) => db.prepare(sql).all(...params),
    runSync: (sql: string, ...params: unknown[]) => {
      const { lastInsertRowid } = db.prepare(sql).run(...params);
      return { lastInsertRowId: lastInsertRowid };
    },
    withTransactionSync: (task: () => void) => {
      db.exec('BEGIN');
      try {
        task();
        db.exec('COMMIT');
      } catch (error) {
        db.exec('ROLLBACK');
        throw error;
      }
    },
  };
}
