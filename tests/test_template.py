from cndash.lanes.parcel_labels import TEMPLATE_NAME
from cndash.pipeline.steps import template_t1


def test_template_t1_finds_the_asym_template(tmp_path):
    assert template_t1(tmp_path) is None
    (tmp_path / "mni_icbm152_t1_tal_nlin_sym_09a.nii").touch()  # the old template is not used
    assert template_t1(tmp_path) is None
    target = tmp_path / "tpl-MNI152NLin2009cAsym" / TEMPLATE_NAME
    target.parent.mkdir()
    target.touch()
    assert template_t1(tmp_path) == target
