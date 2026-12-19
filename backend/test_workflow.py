import unittest
from workflow import graph
class WorkflowTests(unittest.TestCase):
    def test_text(self):
        g=graph('a','b',480,832,49,42,'job')
        self.assertEqual(g['6']['class_type'],'Wan22ImageToVideoLatent')
        self.assertNotIn('start_image',g['6']['inputs'])
        self.assertEqual(g['11']['inputs']['format'],'mp4')
        self.assertEqual(g['10']['inputs']['fps'],24)
    def test_image(self):
        g=graph('a','b',480,832,49,42,'job','image.png')
        self.assertEqual(g['12']['inputs']['image'],'image.png')
        self.assertEqual(g['6']['inputs']['start_image'],['12',0])
    def test_links(self):
        g=graph('a','b',480,832,49,42,'job','image.png')
        for n in g.values():
            for v in n['inputs'].values():
                if isinstance(v,list): self.assertIn(v[0],g)
if __name__=='__main__': unittest.main()
