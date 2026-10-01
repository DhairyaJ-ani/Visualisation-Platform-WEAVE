"""All tunables for relevance, linking and grouping live here."""

# Pages scoring below this against the workspace topic profile are "possibly off-topic".
RELEVANCE_MIN = 0.06
# Within this distance of RELEVANCE_MIN an LLM (if a hosted one is configured) gets the final say.
BORDERLINE_BAND = 0.03
# A page is on-topic if it shares at least this many meaningful terms with the profile (even with a low score) ...
MIN_PROFILE_TERMS = 2
# ... or at least this many named entities.
MIN_PROFILE_ENTITIES = 1
# Fewer other pages than this and relevance cannot be judged yet (the page is accepted as "unknown").
MIN_PROFILE_PAGES = 2

# Two pages are linked only if similarity is at least this AND they share enough meaningful terms/entities.
PAIR_MIN_SIMILARITY = 0.12
PAIR_MIN_SHARED_TERMS = 2
PAIR_MIN_SHARED_ENTITIES = 1
MAX_LINKS_PER_PAGE = 3

# Topic clusters (groups): average cosine similarity needed inside a cluster, and the smallest group.
# Average similarity between two clusters needed to merge them (average linkage: one loose link cannot chain topics together).
CLUSTER_MIN_SIMILARITY = 0.3
CLUSTER_MIN_SIZE = 2

STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before being below between both but by can could did do does doing
    down during each few for from further had has have having he her here hers him his how i if in into is it its itself just me more most my no nor not now of
    off on once only or other our ours out over own same she should so some such than that the their theirs them then there these they this those through to too
    under until up very was we were what when where which while who whom why will with would you your yours get got gets use used using make makes made one two
    new best top like see well way many much even still also may might must shall let lets via per etc vs""".split()
)

# Platform / UI boilerplate that says nothing about a page's subject.
BOILERPLATE = frozenset(
    """youtube watch watched watching video videos subscribe subscribed subscribers subscriber channel channels playlist playlists shorts views view likes like
    comment comments share shared sharing added add adding official lyrics audio remaster remastered hd hq 4k 1080p live stream streaming premiere
    wikipedia reddit twitter facebook instagram tiktok github google bing login log sign signin signup menu home search skip content cookie cookies privacy
    policy terms contact about help settings navigation click here read more download free online website site page pages article articles post posts blog
    edit edited retrieved free encyclopedia jump main sidebar tools actions donate create account""".split()
)

# Words that are fine in text but too generic to count as a "shared topic" on their own.
GENERIC_TERMS = frozenset("game games guide guides best list review reviews tier build builds tips tutorial update version".split())
