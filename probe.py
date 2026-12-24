import requests,feedparser,time,datetime as D
from concurrent.futures import ThreadPoolExecutor
C={
"Interesting Engineering":["https://interestingengineering.com/feed","https://interestingengineering.com/rss"],
"Medical News Today":["https://www.medicalnewstoday.com/feed","https://www.medicalnewstoday.com/rss","https://rss.medicalnewstoday.com/featurednews.xml"],
"Space.com":["https://www.space.com/feeds/all","https://www.space.com/feeds.xml"],
"The Conversation":["https://theconversation.com/us/health/articles.atom","https://theconversation.com/us/articles.atom"],
"Harvard Health":["https://www.health.harvard.edu/blog/feed","https://www.health.harvard.edu/rss"],
"NCCIH":["https://www.nccih.nih.gov/rss","https://www.nccih.nih.gov/news/rss.xml"],
"Cleveland Clinic":["https://health.clevelandclinic.org/feed","https://newsroom.clevelandclinic.org/feed"],
"Live Science":["https://www.livescience.com/feeds/all","https://www.livescience.com/feeds.xml"],
"SciTechDaily":["https://scitechdaily.com/feed/"],
"Tom's Guide":["https://www.tomsguide.com/feeds/all","https://www.tomsguide.com/feeds.xml"],
"Reuters":["https://www.reuters.com/arc/outboundfeeds/rss/category/healthcare-pharmaceuticals/"],
"ScienceDaily Health":["https://www.sciencedaily.com/rss/health_medicine.xml"],
"ScienceDaily Pharmacology":["https://www.sciencedaily.com/rss/health_medicine/pharmacology.xml"],
"The Verge":["https://www.theverge.com/rss/index.xml"],
"The Guardian":["https://www.theguardian.com/science/medical-research/rss","https://www.theguardian.com/society/health/rss"],
"WebMD":["https://rssfeeds.webmd.com/rss/rss.aspx?RSSSource=RSS_PUBLIC","https://www.webmd.com/rss/default.xml"],
"Science News":["https://www.sciencenews.org/feed"],
"MedPage Today":["https://www.medpagetoday.com/rss/headlines.xml","https://www.medpagetoday.com/rss"],
"EurekAlert":["https://www.eurekalert.org/rss/medicine_and_health.xml","https://www.eurekalert.org/rss/medicine_health.xml","https://www.eurekalert.org/rss.xml"],
"Phys.org":["https://phys.org/rss-feed/biology-news/","https://phys.org/rss-feed/"],
"New Scientist":["https://www.newscientist.com/subject/health/feed/","https://www.newscientist.com/feed/home/"],
"The Scientist":["https://www.the-scientist.com/atom/latest","https://www.the-scientist.com/rss"],
"HealthDay":["https://www.healthday.com/feed","https://www.healthday.com/feeds/feed.rss","https://www.healthday.com/stories.rss"],
"Medscape":["https://www.medscape.com/cx/rssfeeds/2700.xml"],
"BioSpace":["https://www.biospace.com/all-news.rss","https://www.biospace.com/rss/news.xml","https://www.biospace.com/FDA.rss"],
"Fierce Biotech":["https://www.fiercebiotech.com/rss/xml"],
"Fierce Pharma":["https://www.fiercepharma.com/rss/xml"],
"Endpoints News":["https://endpts.com/feed/","https://endpoints.news/feed/"],
"NEJM":["https://www.nejm.org/action/showFeed?jc=nejm&type=etoc&feed=rss"],
"The Lancet":["https://www.thelancet.com/rssfeed/lancet_online.xml","https://www.thelancet.com/rssfeed/lancet_current.xml"],
"JAMA":["https://jamanetwork.com/rss/site_3/67.xml"],
"The BMJ":["https://www.bmj.com/rss/news.xml","https://www.bmj.com/rss/recent.xml","https://feeds.bmj.com/bmj/recent"],
"Nature News":["https://www.nature.com/nature.rss","https://www.nature.com/nature/articles?type=news&format=rss"],
"Nature Medicine":["https://www.nature.com/nm.rss"],
"Science News(AAAS)":["https://www.science.org/rss/news_current.xml"],
"Cell":["https://www.cell.com/cell/inpress.rss","https://www.cell.com/cell/current.rss"],
"PLOS":["https://journals.plos.org/plosmedicine/feed/atom"],
"PNAS":["https://www.pnas.org/action/showFeed?type=etoc&feed=rss&jc=pnas"],
"JCI":["https://www.jci.org/rss/press_releases","https://insight.jci.org/rss","https://www.jci.org/rss"],
"NIH":["https://www.nih.gov/news-releases/feed.xml","https://www.nih.gov/news-events/news-releases/rss.xml","https://www.nih.gov/news-events/feed.xml"],
"NCI":["https://www.cancer.gov/publishedcontent/rss/syndication/rss/ncinewsreleases.rss","https://www.cancer.gov/rss/news-releases"],
}
DOM={"Medical News Today":"medicalnewstoday.com","Harvard Health":"health.harvard.edu","NCCIH":"nccih.nih.gov","Cleveland Clinic":"clevelandclinic.org","Reuters":"reuters.com","WebMD":"webmd.com","MedPage Today":"medpagetoday.com","EurekAlert":"eurekalert.org","HealthDay":"healthday.com","Medscape":"medscape.com","BioSpace":"biospace.com","Endpoints News":"endpoints.news","NEJM":"nejm.org","The Lancet":"thelancet.com","JAMA":"jamanetwork.com","The BMJ":"bmj.com","Science News(AAAS)":"science.org","Cell":"cell.com","PNAS":"pnas.org","JCI":"jci.org","NIH":"nih.gov","NCI":"cancer.gov","Fierce Biotech":"fiercebiotech.com","Fierce Pharma":"fiercepharma.com","The Scientist":"the-scientist.com","PLOS":"plos.org","Interesting Engineering":"interestingengineering.com","New Scientist":"newscientist.com"}
for n,d in DOM.items(): C.setdefault(n,[]).append(f"https://news.google.com/rss/search?q=site:{d}+when:7d&hl=en-US&gl=US&ceid=US:en")
now=time.time()
def t(a):
    n,u=a
    try:
        r=requests.get(u,headers={"User-Agent":"Mozilla/5.0 (darusazha-news-bot)"},timeout=15);f=feedparser.parse(r.content)
        ds=[time.mktime(x) for e in f.entries if (x:=e.get("published_parsed") or e.get("updated_parsed"))]
        return f"{n} | {r.status_code} | n={len(f.entries)} | 7d={sum(now-x<7*86400 for x in ds)} | {u} | {' // '.join(e.get('title','')[:60] for e in f.entries[:3])}"
    except Exception as e: return f"{n} | ERR {type(e).__name__} | {u}"
with ThreadPoolExecutor(16) as p:
    for l in p.map(t,[(n,u) for n,us in C.items() for u in us]): print("PROBE",l)
