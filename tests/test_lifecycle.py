import sqlite3
import unittest
from app.intake.lifecycle import migrate, transition

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE intake_lessons(id TEXT PRIMARY KEY, submitted INTEGER NOT NULL)')
        self.db.executemany('INSERT INTO intake_lessons VALUES(?,?)',[('a',0),('b',1)])
        self.db.commit()
        migrate(self.db)
    def status(self, key):
        return self.db.execute('SELECT status FROM intake_lifecycle WHERE lesson=?',(key,)).fetchone()[0]
    def test_migration(self):
        self.assertEqual(self.status('a'),'registered')
        self.assertEqual(self.status('b'),'video_received')
        migrate(self.db)
        self.assertEqual(self.status('b'),'video_received')
    def test_flow(self):
        transition(self.db,'a','awaiting_video','service')
        with self.db: self.db.execute("UPDATE intake_lessons SET submitted=1 WHERE id='a'")
        transition(self.db,'a','under_review','coach')
        transition(self.db,'a','completed','coach')
        migrate(self.db)
        self.assertEqual(self.status('a'),'completed')
    def test_denials(self):
        with self.assertRaises(PermissionError): transition(self.db,'b','under_review','guest')
        with self.assertRaises(ValueError): transition(self.db,'a','completed','coach')
        self.assertEqual(self.status('a'),'registered')
    def test_new_delete(self):
        with self.db: self.db.execute("INSERT INTO intake_lessons VALUES('c',0)")
        self.assertEqual(self.status('c'),'registered')
        with self.db: self.db.execute("DELETE FROM intake_lessons WHERE id='c'")
        self.assertIsNone(self.db.execute("SELECT status FROM intake_lifecycle WHERE lesson='c'").fetchone())
if __name__=='__main__': unittest.main()
