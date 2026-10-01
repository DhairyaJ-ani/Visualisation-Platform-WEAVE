import json

from sqlalchemy.orm import Session

from app.models import Edge, Group, Node, Workspace
from app.services import ensure_session, log_event, new_id, utcnow


def create_sample(db: Session) -> Workspace:
    workspace = Workspace(
        id=new_id(),
        name="AI Healthcare",
        description="A starter map for clinical machine-learning research.",
        notes="Sources for models, data, regulation, and privacy. Arrange, connect, and annotate from here.",
        color="#d6ff4a",
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(workspace)
    db.flush()
    ensure_session(db, workspace)

    group = Group(
        id=new_id(),
        workspace_id=workspace.id,
        name="Clinical sources",
        color="#243028",
        notes="Primary material on data, regulation, and privacy.",
        x=40,
        y=40,
        width=760,
        height=520,
    )
    db.add(group)
    db.flush()

    specs = [
        {
            "title": "Machine learning",
            "url": "https://en.wikipedia.org/wiki/Machine_learning",
            "category": "background",
            "tags": ["machine-learning", "background"],
            "notes": "Shared vocabulary for the rest of the map.",
            "preview": "Overview of supervised and unsupervised learning.",
            "x": 860,
            "y": 70,
            "group": False,
        },
        {
            "title": "Natural language processing",
            "url": "https://en.wikipedia.org/wiki/Natural_language_processing",
            "category": "paper",
            "tags": ["nlp", "paper"],
            "notes": "Bridge between clinical text and the model overview.",
            "preview": "How text becomes features for clinical models.",
            "x": 860,
            "y": 320,
            "group": False,
        },
        {
            "title": "FDA: AI in medical devices",
            "url": "https://www.fda.gov/medical-devices/software-medical-device-samd/artificial-intelligence-and-machine-learning-software-medical-device",
            "category": "documentation",
            "tags": ["regulation", "healthcare"],
            "notes": "Regulatory frame for software as a medical device.",
            "preview": "FDA guidance on AI/ML-enabled devices.",
            "x": 80,
            "y": 120,
            "group": True,
        },
        {
            "title": "MIMIC-III",
            "url": "https://en.wikipedia.org/wiki/MIMIC-III",
            "category": "reference",
            "tags": ["dataset", "clinical"],
            "notes": "Common critical-care dataset cited across the papers.",
            "preview": "De-identified ICU data used in clinical ML.",
            "x": 400,
            "y": 120,
            "group": True,
        },
        {
            "title": "HIPAA",
            "url": "https://en.wikipedia.org/wiki/Health_Insurance_Portability_and_Accountability_Act",
            "category": "important",
            "tags": ["privacy", "important"],
            "notes": "Privacy constraint that limits how clinical data can move.",
            "preview": "US health-data privacy rules.",
            "x": 240,
            "y": 320,
            "group": True,
        },
        {
            "title": "What is still missing?",
            "url": "https://www.who.int/news-room/questions-and-answers/item/artificial-intelligence-in-health",
            "category": "question",
            "tags": ["open-question", "to-read"],
            "notes": "Need a source on evaluation in real clinics, not only benchmarks.",
            "preview": "Open question for the next reading session.",
            "x": 1180,
            "y": 180,
            "group": False,
        },
    ]

    created: dict[str, Node] = {}
    for spec in specs:
        node = Node(
            id=new_id(),
            workspace_id=workspace.id,
            group_id=group.id if spec["group"] else None,
            title=spec["title"],
            url=spec["url"],
            domain=_domain(spec["url"]),
            favicon="",
            preview=spec["preview"],
            category=spec["category"],
            tags_json=json.dumps(spec["tags"]),
            notes=spec["notes"],
            x=spec["x"],
            y=spec["y"],
        )
        db.add(node)
        created[spec["title"]] = node
        log_event(
            db,
            workspace,
            "page_added",
            {"title": node.title, "url": node.url, "node_id": node.id},
            force=True,
        )
    db.flush()

    links = [
        ("Machine learning", "Natural language processing", "related", ""),
        ("Natural language processing", "FDA: AI in medical devices", "reference", ""),
        ("MIMIC-III", "FDA: AI in medical devices", "reference", "dataset cited"),
        ("FDA: AI in medical devices", "HIPAA", "supports", ""),
        ("Machine learning", "What is still missing?", "custom", "open question"),
    ]
    for source, target, relation, label in links:
        db.add(
            Edge(
                id=new_id(),
                workspace_id=workspace.id,
                source_id=created[source].id,
                target_id=created[target].id,
                relation=relation,
                label=label,
            )
        )
    db.commit()
    db.refresh(workspace)
    return workspace


def _domain(url: str) -> str:
    host = url.split("//", 1)[-1].split("/", 1)[0]
    return host.removeprefix("www.")
