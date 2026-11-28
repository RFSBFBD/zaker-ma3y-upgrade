from app.orchestration.study import retrieve, segment_transcript


def _lec():
    paras = []
    for i, n in enumerate(["كراتو", "درومال", "اوزيل", "سالدين", "فريكس", "ناتول"]):
        paras.append(f"وحدة {n} هي وحدة رقم {i + 1} في النظام. وظيفتها الأساسية إنها بتنظم مادة رقم {i} في الجسم الافتراضي. "
                     f"بتحتوي على حوالي {i + 40} ألف خلية من النوع الخاص بيها، وبتفرز إنزيم مخصوص لما المستوى يزيد.")
    return "\n\n".join(paras)


def test_short_paragraph_stays_in_one_segment():
    segs = segment_transcript(_lec())
    hit = [s for s in segs if "وحدة درومال" in s.text]
    assert len(hit) == 1 and "وظيفتها الأساسية" in hit[0].text and "ألف خلية" in hit[0].text


def test_rare_name_beats_repeated_common_word():
    segs = segment_transcript(_lec())
    got = retrieve(segs, "إيه وظيفة وحدة الدرومال؟", 3)
    assert any("درومال" in s.text for s in got)


def test_long_paragraph_is_still_cut_at_sentences():
    long = " ".join(f"جملة رقم {i} فيها كلام كتير عن موضوع مختلف." for i in range(60))
    assert len(segment_transcript(long)) > 3
