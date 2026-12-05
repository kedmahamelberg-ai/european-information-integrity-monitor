"""Constrain copy length without replaying or weakening source decisions."""
import json,os,re,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as c

class TickerSchemaTests(unittest.TestCase):
    def test_every_ticker_generation_stage_enforces_existing_bound(self):
        for kwargs in ({},{'classification':False,'topic_review':True},
                       {'classification':False,'topic_candidates':{'water':'Protect water supply.'}},
                       {'classification':False,'ai_review':True}):
            requests=[]
            def capture(request,**ignored):
                requests.append(json.loads(request.data))
                raise RuntimeError('captured schema')
            with self.subTest(kwargs=kwargs),patch.dict(os.environ,OPENAI_API_KEY='test'),patch.object(c.urllib.request,'urlopen',side_effect=capture):
                with self.assertRaisesRegex(RuntimeError,'captured schema'):
                    c.ask_openai('The strategic reserve protects water supply.',**kwargs)
            pattern=requests[0]['text']['format']['schema']['properties']['ticker_message']['pattern']
            self.assertIsNotNone(re.fullmatch(pattern,' '.join(['word']*18)))
            self.assertIsNone(re.fullmatch(pattern,' '.join(['word']*19)))
            self.assertIsNotNone(re.fullmatch(pattern,''))
            self.assertEqual(len(requests),1)

if __name__=='__main__':unittest.main()
