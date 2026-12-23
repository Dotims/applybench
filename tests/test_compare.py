import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from applybench.judge.compare import is_blank, same, text_key
from applybench.tasks.model import Compare


@pytest.mark.parametrize(
    ("compare", "got", "want", "region"),
    [
        (Compare.TEXT, "  élodie  ", "Élodie", ""),
        (Compare.TEXT, "New   York", "new york", ""),
        (Compare.EMAIL, " Anna.Mazur@Example.com ", "anna.mazur@example.com", ""),
        (Compare.PHONE, "+44 7700 900123", "+447700900123", "PL"),
        (Compare.PHONE, "07700 900 123", "+447700900123", "GB"),
        (Compare.PHONE, "(212) 555-0142", "+12125550142", "US"),
        (Compare.DATE, "2027-03-01", "2027-03-01", ""),
        (Compare.DATE, "01.03.2027", "2027-03-01", ""),
        (Compare.NUMBER, "18000", 18000, ""),
        (Compare.NUMBER, "18000.0", 18000, ""),
        (Compare.NUMBER, "1.8e4", 18000, ""),
        (Compare.URL, "profiles.example.org/in/anna/", "https://profiles.example.org/in/anna", ""),
        (Compare.URL, "HTTP://www.Example.com", "https://example.com", ""),
        (Compare.CHOICE, "yes", "yes", ""),
        (Compare.FLAG, True, True, ""),
    ],
)
def test_values_that_mean_the_same_are_equal(
    compare: Compare, got: object, want: object, region: str
) -> None:
    assert same(compare, got, want, region)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("compare", "got", "want", "region"),
    [
        (Compare.TEXT, "Elodie", "Élodie", ""),
        (Compare.TEXT, "", "Anna", ""),
        (Compare.EMAIL, "anna@example.org", "anna@example.com", ""),
        (Compare.PHONE, "07700 900123", "+447700900123", "PL"),
        (Compare.PHONE, "+44 7700 900124", "+447700900123", "GB"),
        (Compare.PHONE, "call me", "+447700900123", "GB"),
        (Compare.DATE, "2027-03-02", "2027-03-01", ""),
        (Compare.DATE, "soon", "2027-03-01", ""),
        (Compare.NUMBER, "18001", 18000, ""),
        (Compare.NUMBER, "18.000", 18000, ""),
        (Compare.NUMBER, "18 000", 18000, ""),
        (Compare.NUMBER, "18_000", 18000, ""),
        (Compare.NUMBER, "about 18000", 18000, ""),
        (Compare.URL, "https://example.com/other", "https://example.com", ""),
        (Compare.CHOICE, "no", "yes", ""),
        (Compare.FLAG, False, True, ""),
    ],
)
def test_values_that_differ_are_not_equal(
    compare: Compare, got: object, want: object, region: str
) -> None:
    assert not same(compare, got, want, region)  # type: ignore[arg-type]


def test_a_national_number_is_read_in_the_country_of_the_form() -> None:
    assert same(Compare.PHONE, "7700 900123", "+447700900123", "GB")
    assert not same(Compare.PHONE, "7700 900123", "+447700900123", "US")


@given(st.text())
def test_text_normalisation_is_idempotent(value: str) -> None:
    assert text_key(text_key(value)) == text_key(value)


@given(st.text(min_size=1).filter(lambda value: value.strip() != ""))
def test_text_is_equal_to_itself_with_extra_spacing_and_case(value: str) -> None:
    assert (
        same(Compare.TEXT, f"  {value.upper()}  ", value)
        or value.upper().casefold() != value.casefold()
    )


@given(st.integers(min_value=0, max_value=10**7))
def test_a_whole_number_equals_itself_with_a_decimal_part_of_zero(value: int) -> None:
    assert same(Compare.NUMBER, str(value), value)
    assert same(Compare.NUMBER, f"{value}.00", value)
    assert not same(Compare.NUMBER, f"{value}.5", value)


@given(st.sampled_from(list(Compare)), st.one_of(st.none(), st.just(""), st.just("   ")))
def test_an_empty_field_never_matches(compare: Compare, empty: str | None) -> None:
    if compare is not Compare.FLAG:
        assert not same(compare, empty, "anything")
    assert is_blank(empty)


scalars = st.one_of(st.none(), st.booleans(), st.integers(), st.floats(), st.text(max_size=40))
anything = st.recursive(
    scalars,
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=5), inner, max_size=3)
    ),
    max_leaves=6,
)


@given(st.sampled_from(list(Compare)), anything, anything, st.sampled_from(["", "GB", "US", "ZZ"]))
@example(Compare.NUMBER, 10**400, 5, "")
@example(Compare.NUMBER, "9" * 400, 5, "")
@example(Compare.NUMBER, "1e999", 5, "")
@example(Compare.NUMBER, "nan", 5, "")
@example(Compare.DATE, "0000-00-00\x00", "2027-01-01", "")
def test_comparison_never_raises(compare: Compare, got: object, want: object, region: str) -> None:
    assert same(compare, got, want, region) in (True, False)  # type: ignore[arg-type]


def test_a_number_no_float_can_hold_is_not_equal_to_anything() -> None:
    assert not same(Compare.NUMBER, 10**400, 10**400)
    assert not same(Compare.NUMBER, "1e999", "1e999")
    assert not same(Compare.NUMBER, "nan", "nan")
