"""Kit reference tests for the source snapshot helper."""
import hashlib
import os
import stat
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from foley_engine.lib.source_copy import _identity, copy_source

class SourceCopy(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/'input.mp4';self.src.write_bytes(b'original'*4096);self.out=self.root/'copy.mp4'
    def copy(self,**kw):return copy_source(self.src,self.out,max_bytes=100000,**kw)
    def test_exact_copy(self):
        r=self.copy();self.assertEqual(self.src.read_bytes(),self.out.read_bytes());self.assertEqual(r['sha256'],hashlib.sha256(self.src.read_bytes()).hexdigest());self.assertEqual(r['original_basename'],'input.mp4')
    def test_no_replace(self):
        self.out.write_bytes(b'foreign');
        with self.assertRaises(FileExistsError):self.copy()
        self.assertEqual(self.out.read_bytes(),b'foreign')
    def test_wrong_hash_and_no_partial(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_HASH_CHANGED'):self.copy(expected_sha='0'*64)
        self.assertFalse(self.out.exists());self.assertFalse(list(self.root.glob('*.part')))
    def test_size_limit(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_SIZE_LIMIT'):copy_source(self.src,self.out,max_bytes=1)
    def test_cancel(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_CANCELLED'):self.copy(cancelled=lambda:True)
        self.assertFalse(self.out.exists());self.assertFalse(list(self.root.glob('*.part')))
    def test_mutation_detected(self):
        first=True
        def mutate():
            nonlocal first
            if first:
                first=False
                with self.src.open('ab') as f:f.write(b'changed')
            return False
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):self.copy(cancelled=mutate)
        self.assertFalse(self.out.exists());self.assertFalse(list(self.root.glob('*.part')))
    def test_symlink_rejected(self):
        link=self.root/'linked.mp4'
        try:link.symlink_to(self.src)
        except OSError:self.skipTest('symlink not available')
        with self.assertRaises(ValueError):copy_source(link,self.out,max_bytes=100000)

    def test_bad_limit_and_expected_hash(self):
        for value in (0,-1,True,"100000"):
            with self.subTest(max_bytes=value),self.assertRaisesRegex(ValueError,'BAD_LIMIT'):
                copy_source(self.src,self.out,max_bytes=value)
            self.assertFalse(self.out.exists())
        for value in ("0"*63,"A"*64,"z"*64,123):
            with self.subTest(expected_sha=value),self.assertRaisesRegex(ValueError,'BAD_EXPECTED_HASH'):
                copy_source(self.src,self.out,max_bytes=100000,expected_sha=value)
            self.assertFalse(self.out.exists())

    def test_unsafe_target_parent(self):
        parent=self.root/'not-a-directory'
        parent.write_bytes(b'x')
        with self.assertRaisesRegex(ValueError,'UNSAFE_TARGET_PARENT'):
            copy_source(self.src,parent/'out.mp4',max_bytes=100000)
        self.assertFalse((parent/'out.mp4').exists())
        self.assertFalse(list(self.root.glob('*.part')))

    def test_mutation_after_complete_read(self):
        calls={'n':0}
        def mutate():
            calls['n']+=1
            if calls['n']==2:
                with self.src.open('ab') as f:f.write(b'changed')
            return False
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):
            copy_source(self.src,self.out,max_bytes=100000,cancelled=mutate)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('*.part')))

    def test_mtime_change_after_complete_read(self):
        calls={'n':0}
        def mutate_mtime():
            calls['n']+=1
            if calls['n']==2:
                st=self.src.stat()
                os.utime(self.src,ns=(st.st_atime_ns,st.st_mtime_ns+2_000_000_000))
            return False
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):
            copy_source(self.src,self.out,max_bytes=100000,cancelled=mutate_mtime)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('*.part')))

    def test_identity_birthtime_and_other_stat_fallbacks(self):
        base=dict(st_mode=stat.S_IFREG|0o644,st_dev=1,st_ino=2,st_size=3,
                  st_mtime_ns=4,st_ctime_ns=5,st_file_attributes=0)
        self.assertEqual(_identity(SimpleNamespace(**base,st_birthtime=6.0)),
                         (1,2,3,4,6_000_000_000))
        self.assertEqual(_identity(SimpleNamespace(**base)),(1,2,3,4,5))
        self.assertEqual(_identity(SimpleNamespace(**base,st_birthtime_ns=7)),
                         (1,2,3,4,7))
        with self.assertRaisesRegex(ValueError,'UNSAFE_SOURCE'):
            _identity(SimpleNamespace(st_mode=stat.S_IFDIR,st_file_attributes=0))

