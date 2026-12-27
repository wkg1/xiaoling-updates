"""One-shot public reader. A single small JSON request enters on stdin."""
from pathlib import Path
import json,sys
from urllib.parse import urlsplit
if __name__=='__main__':sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from localweb.fetch import Reader,WebError
from localweb.live import weather,news
from localweb.pages import search,article
from localweb.routing import Request,validate_url,safe_query

def probe(reader):
    # Use the same reader and providers as a normal lookup. Nothing from the
    # conversation, including its wording, is needed to check availability.
    try:
        rows=search(reader,'Python 官网')
    except WebError:
        rows=[]
    if rows:
        best=next((r for r in rows if urlsplit(r['url']).hostname in ('www.python.org','python.org')),rows[0])
        return '联网查询已开启。我刚搜了“Python 官网”，收到了搜索结果。你可以点开下面的来源核对。',[best]
    # A search provider can be down while direct reading still works.
    try:
        rows=article(reader,'https://www.python.org/about/')
    except WebError:
        raise WebError('这次搜索和网页读取都没成功。可以稍后再试，本地聊天仍然可用。') from None
    return '联网查询已开启。我读到了 Python 官网的介绍页，但这次搜索没有返回可用结果。你仍可以发公开网页链接给我。',rows

def handle(data,reader=None):
    req=Request(**data)
    if type(req.offset)!=int or type(req.days)!=int or not isinstance(req.query,str):
        raise WebError('查询参数不正确。')
    r=reader or Reader()
    answer=''
    if req.kind=='search':
        rows=search(r,safe_query(req.query))
    elif req.kind=='probe':
        if req.query:raise WebError('联网检测不接收自定义内容。')
        answer,rows=probe(r)
    elif req.kind=='page':
        rows=article(r,validate_url(req.query))
    elif req.kind=='news':
        answer,rows=news(r,req.query)
    elif req.kind=='weather':
        answer,rows=weather(r,req.query,req.offset,req.days)
    else:raise WebError('仅支持网页搜索、阅读链接、查天气或新闻。')
    return {'answer':answer,'sources':rows}

def main():
    try:
        line=sys.stdin.buffer.read(16385)
        if len(line)>16384:raise ValueError()
        output=handle(json.loads(line))
    except WebError as e:output={'error':str(e)}
    except Exception:output={'error':'没有读到可核实的公开资料，请稍后再试或换个来源。'}
    sys.stdout.buffer.write(json.dumps(output,ensure_ascii=False,allow_nan=False).encode('utf-8','replace'))
    sys.stdout.buffer.flush()

if __name__=='__main__':main()
