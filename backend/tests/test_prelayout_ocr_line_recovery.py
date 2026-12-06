import pytest

from prelayout_core.ocr_line_recovery import recover_lines


def characters(text, boxes, status='accepted'):
    return [{'ocr_text': token, 'model_bbox': box, 'status': status}
            for token, box in zip(text, boxes)]


def tilted_columns():
    return characters('甲乙…丙丁…', [
        [100, 10, 130, 40], [108, 40, 136, 68], [125, 70, 134, 90],
        [56, 40, 84, 68], [64, 70, 92, 98], [80, 100, 89, 120],
    ])


@pytest.mark.parametrize('orientation', ['vertical', 'horizontal'])
def test_tilted_columns_keep_narrow_dots_and_original_reading_order(orientation):
    glyphs = tilted_columns()
    if orientation == 'horizontal':
        # Reflect the vertical cross-axis, then transpose it into row order.
        for glyph in glyphs:
            x1, y1, x2, y2 = glyph['model_bbox']
            glyph['model_bbox'] = [y1, 160 - x2, y2, 160 - x1]
    assert recover_lines(glyphs, orientation) == ['甲乙…', '丙丁…']


def test_leading_punctuation_above_the_body_does_not_discard_other_columns():
    glyphs = characters('…甲乙丙丁', [
        [114, 0, 120, 20], [100, 80, 120, 100], [100, 104, 120, 124],
        [60, 80, 80, 100], [60, 104, 80, 124],
    ])
    assert recover_lines(glyphs, 'vertical') == ['…甲乙', '丙丁']


def test_valid_model_box_can_supply_a_prolongation_mark_that_missed_the_ink_mask():
    glyphs = characters('甲乙ー丙丁', [
        [100, 10, 120, 30], [100, 34, 120, 54], [108, 58, 113, 78],
        [60, 10, 80, 30], [60, 34, 80, 54],
    ])
    glyphs[2]['status'] = 'no_ink'
    assert recover_lines(glyphs, 'vertical') == ['甲乙ー', '丙丁']


@pytest.mark.parametrize('boxes', [
    [[10, 10, 30, 30], [34, 10, 54, 30], [58, 10, 78, 30], [82, 10, 102, 30]],
    [[84, 88, 109, 112], [41, 86, 68, 114], [84, 117, 108, 139], [43, 114, 66, 142]],
    [[10, 10, 30, 30], [35, 35, 55, 55], [60, 60, 80, 80], [85, 85, 105, 105]],
    [[10, 10, 30, 30], [10, 34, 30, 54], [10, 58, 30, 78], [50, 10, 70, 30]],
    [[84, 88, 109, 112], [84, 117, 108, 139], [41, 86, 46, 91], [43, 114, 48, 119]],
])
@pytest.mark.parametrize('orientation', ['vertical', 'horizontal'])
def test_uncertain_layout_does_not_create_a_break(boxes, orientation):
    assert recover_lines(characters('甲乙丙丁', boxes), orientation) is None


def test_large_font_jump_between_separate_columns_is_rejected():
    glyphs = characters('甲乙丙丁', [
        [100, 0, 140, 40], [100, 45, 140, 85],
        [50, 0, 60, 10], [50, 15, 60, 25],
    ])
    assert recover_lines(glyphs, 'vertical') is None
