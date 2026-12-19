"""Who may answer a Group Chats message: plain rules, before any model call."""
import pytest

from app.personas.registry import CHARACTERS
from app.services.group_routing import choose, mentions
from app.services.group_talk import USER, Group, Line, Member


def room(*keys, lines=()):
    return Group("a group chat", tuple(Member(key, CHARACTERS[key].name, CHARACTERS[key].role) for key in keys), tuple(lines))


FAMILY = ("maa", "papa", "arjun", "ananya")


@pytest.mark.parametrize("text, found", [
    ("@Maa what's for dinner?", ("maa",)),
    ("@papa @MAA hello", ("papa", "maa")),
    ("@Didi and @Bhaiya, help", ("ananya", "arjun")),
    ("@Maa @Maa", ("maa",)),
    ("write to maa@example.com", ()),
    ('she said "@Maa is busy"', ()),
    ("type `@Papa` in the box", ()),
    ("@Kiara are you here?", ()),       # not in this group
])
def test_mentions_are_members_in_written_order(text, found):
    assert mentions(text, FAMILY) == found


def test_one_mention_gets_that_companion_alone():
    picked = choose("@Papa can you help me with taxes?", room(*FAMILY), most=3, everyone_most=4)
    assert (picked.required, picked.optional, picked.not_asked, picked.to) == (("papa",), (), (), "papa")


def test_several_mentions_answer_in_order_and_the_rest_are_reported():
    picked = choose("@Ananya @Maa @Papa @Arjun who's free on Sunday?", room(*FAMILY), most=3, everyone_most=4)
    assert picked.required == ("ananya", "maa", "papa") and picked.not_asked == ("arjun",)
    assert picked.optional == () and picked.to == "everyone"


def test_someone_brought_up_by_name_may_add_a_word():
    picked = choose("Maa, do you think Papa will agree?", room(*FAMILY), most=3, everyone_most=4)
    assert picked.required == ("maa",) and picked.optional == ("papa",)


def test_a_message_to_everyone_offers_up_to_four():
    picked = choose("What do you all think about my new haircut?", room("maa", "papa", "arjun", "ananya", "meera", "aarav"),
                    most=3, everyone_most=4)
    assert picked.everyone and picked.required == () and len(picked.optional) == 4 and picked.most == 3


def test_an_ordinary_message_offers_the_most_relevant_companions():
    picked = choose("I have a job interview tomorrow and my resume needs work", room("maa", "aarav", "kabir", "arjun"),
                    most=3, everyone_most=4)
    assert set(picked.optional[:2]) == {"kabir", "arjun"} and picked.required == ()


def test_ties_go_to_whoever_has_said_least_lately():
    lines = (Line(USER, "hi"), Line("maa", "hello beta"), Line(USER, "ok"), Line("papa", "haan"))
    picked = choose("Nothing much today", room("maa", "papa", "arjun", lines=lines), most=3, everyone_most=4)
    assert picked.optional[0] == "arjun"


def test_a_short_answer_goes_back_to_whoever_asked():
    lines = (Line(USER, "I'm home"), Line("papa", "How was the drive?"))
    picked = choose("long but fine", room("maa", "papa", lines=lines), most=3, everyone_most=4)
    assert picked.required == ("papa",)


def test_distress_gets_one_gentle_answer_and_so_does_what_follows():
    picked = choose("I want to die", room(*FAMILY), most=3, everyone_most=4)
    assert picked.serious and picked.most == 1
    after = choose("idk", room(*FAMILY), most=3, everyone_most=4, safety_shown=True)
    assert after.serious and after.most == 1
    mentioned = choose("@Maa @Papa I feel hopeless", room(*FAMILY, lines=(Line(USER, "I want to die"),)), most=3,
                       everyone_most=4)
    assert mentioned.required == ("maa",) and mentioned.not_asked == ("papa",)
