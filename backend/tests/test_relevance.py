from types import SimpleNamespace

from app.ai.organize.relevance import candidate_pairs, score_relevance, tokens, topic_clusters


def N(i, title, text="", preview=""):
    return SimpleNamespace(id=i, title=title, content_text=text, preview=preview, meta=None, notes="", url=f"https://x/{i}")


WUWA = [
    N("a", "Wuthering Waves Tier List - Best Resonators", "Wuthering Waves is an open world gacha game. Hsin is a resonator in Wuthering Waves. Tier list of resonators and banners."),
    N("b", "Wuthering Waves Banner Guide", "Wuthering Waves banners, convene pulls and pity. Resonators like Hsin appear on limited banners in the gacha game."),
    N("c", "Genshin Impact gacha pity guide", "Genshin Impact is a gacha game. Banner pulls and pity system explained for characters and weapons."),
]
HSIN = N("d", "HSIN GUIDE - Wuthering Waves", "Hsin resonator guide for Wuthering Waves: best weapons, echoes and team. Watch the video, subscribe, added to playlist.")
RICK = N("e", "Rick Astley - Never Gonna Give You Up (Official Video)", "Never gonna give you up, never gonna let you down. Watch on YouTube. Subscribe. Added to playlist.")


def rel(extra):
    return score_relevance(WUWA + [extra], "Best gacha games", "Wuthering Waves research")


def test_hsin_guide_is_relevant_and_rick_astley_is_off_topic():
    assert rel(HSIN)["d"].status == "relevant"
    off = rel(RICK)["e"]
    assert off.status == "off_topic" and off.score < 0.06


def test_boilerplate_is_not_a_topic():
    assert tokens("Watch subscribe added official video never gonna give you up") == ["never", "gonna", "give"] or "watch" not in tokens("watch added")
    assert "watch" not in tokens("Watch this video, subscribe, added to playlist")
    assert "added" not in tokens("added")


def test_no_link_or_cluster_on_generic_words():
    pairs = candidate_pairs(WUWA + [HSIN, RICK])
    assert not any("e" in (p.a, p.b) for p in pairs)  # Rick Astley is never linked
    assert any({p.a, p.b} == {"a", "d"} for p in pairs)
    for p in pairs:
        assert p.shared_entities or len(p.shared_terms) >= 2
        assert p.label.startswith("Both about ")
        assert "watch" not in p.reason.lower()
    clusters = topic_clusters(WUWA + [HSIN, RICK], pairs)
    assert all("e" not in members for _l, members in clusters)


def test_two_videos_do_not_group_just_for_being_videos():
    v1 = N("v1", "Cooking pasta carbonara", "Carbonara recipe with eggs and pecorino.")
    v2 = N("v2", "Rust borrow checker explained", "Ownership, lifetimes and the borrow checker in Rust.")
    assert candidate_pairs([v1, v2]) == []


def test_unknown_when_workspace_is_too_small():
    out = score_relevance([HSIN, RICK], "Best gacha games")
    assert {r.status for r in out.values()} == {"unknown"}


def test_two_topics_form_two_groups_not_one_chain():
    g = "Genshin Impact gacha game banner pity pulls characters weapons primogems Genshin Impact."
    w = "Wuthering Waves gacha game banner pity pulls resonators weapons Hsin Wuthering Waves."
    nodes = [N("w1", "Wuthering Waves tier list", w), N("w2", "Wuthering Waves banner guide", w + " guide"), N("w3", "HSIN guide Wuthering Waves", w + " Hsin"),
             N("g1", "Genshin Impact pity guide", g), N("g2", "Genshin Impact banners", g + " schedule"), N("g3", "Genshin Impact weapons", g + " tier")]
    clusters = topic_clusters(nodes, candidate_pairs(nodes))
    sets = sorted(sorted(m) for _l, m in clusters)
    assert sets == [["g1", "g2", "g3"], ["w1", "w2", "w3"]]
