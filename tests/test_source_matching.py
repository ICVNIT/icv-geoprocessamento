import pytest
from icv_geo.dashboard.catalog import Catalog
from icv_geo.dashboard.defaults import resolve, configure, apply, source_key
from icv_geo.dashboard.source_matching import identify


def sinaflor():
    return dict(id='example', uf='BRA', source='Embargos IBAMA/PAMGIA', stage='original',
                filename='sinaflor_proj_externo_merge_a.shp',
                original={'schema': {c:'object' for c in ['uf','nu_autoriz','tipo_ativi','dt_valid_i','dt_valid_f']},
                          'geometry_types':{'MultiPolygon':12}})


def test_sinaflor_corrects_wrong_source_and_saved_default_without_changing_record(tmp_path):
    catalog=Catalog(tmp_path)
    record=sinaflor()
    catalog.set_default(source_key(record),'bra_ibama_embargo')
    result=resolve(catalog,record)
    assert result['workflow']=='bra_asv' and result['automatic'] is True
    assert 'anteriormente' in result['message']
    assert record['source']=='Embargos IBAMA/PAMGIA'
    assert catalog.default(source_key(record))=='bra_ibama_embargo'


@pytest.mark.parametrize('filename',['sinaflor_proj_externo_merge_a.shp','SIN AFLOR.shp','sinaflor_proj_externo_merge_a.zip'])
def test_only_explicit_names_are_matched(filename):
    record=sinaflor()
    record['filename']=filename
    result=identify(record)
    assert (result is None)==(filename=='SIN AFLOR.shp')


def test_changed_schema_and_wrong_geometry_block_known_file(tmp_path):
    record=sinaflor()
    record['original']['schema'].pop('nu_autoriz')
    result=resolve(Catalog(tmp_path),record)
    assert result['workflow'] is None and 'nu_autoriz' in result['message']
    with pytest.raises(ValueError,match='estrutura mudou'):
        apply(Catalog(tmp_path),record,{'workflow':'bra_ibama_embargo'})
    record=sinaflor()
    record['original']['geometry_types']={'Point':3}
    assert identify(record)['workflow'] is None


def test_backend_rejects_incompatible_manual_choice(tmp_path):
    with pytest.raises(ValueError,match='incompatível'):
        configure(Catalog(tmp_path),sinaflor(),{'workflow':'bra_ibama_embargo'})


def test_respects_scope_references_and_explicit_field_mapping():
    record=sinaflor()
    record['uf']='GO'
    assert identify(record) is None
    record=sinaflor()
    record['stage']='reference'
    assert identify(record) is None
    record=sinaflor()
    record['mapped_schema']={c:'object' for c in ['uf','numero_autorizacao','dt_valid_i','dt_valid_f']}
    assert identify(record)['workflow'] is None


def test_monthly_reload_receives_same_rule(tmp_path):
    catalog=Catalog(tmp_path)
    for month in ['2026-09','2026-10']:
        record=sinaflor()
        record.update(id=month, month=month, source='Nome livre')
        assert resolve(catalog,record)['workflow']=='bra_asv'
