"""Synthetic regression tests for chart evidence, chart sizing, editing and packaging."""
from pathlib import Path
import tempfile, sys, subprocess, json, csv, math, statistics
import xml.etree.ElementTree as ET

root=Path(__file__).resolve().parents[1]
ga=(root/'scripts/render_ga.py').exists()
engine="ga" if ga else "apparatus"
ex=root/'examples'/f'minimal_{engine}_example'

def run(script,*args,code=0):
    proc=subprocess.run([sys.executable,str(root/'scripts'/(script+'.py')),*map(str,args)],
                        capture_output=True,encoding="utf8",timeout=90)
    assert proc.returncode==code,(script,proc.returncode,proc.stdout[-450:],proc.stderr[-600:])

def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
    return path

def load(path):
    return json.loads(path.read_text(encoding="utf8"))

def test(d):
    def chart(name,csv_path,spec,expect=0):
        mp=d/(name+'.json')
        run('render_data_chart','--data',csv_path,'--chart-spec',save(d/'chart-spec.json',spec),
            '--out-prefix',d/name,'--out-mapping',mp,code=expect)
        if expect:
            return
        doc=ET.parse(d/(name+'.svg'))
        data=load(mp)
        ids=[e.get("id") for e in doc.iter() if e.get("id")]
        assert not doc.findall('.//{*}image') and len(ids)==len(set(ids))
        for key,val in data['svg_to_data'].items():
            assert key in ids
            for row in val.get("row_indices") or [val["row_index"]]:
                assert key in data['data_to_svg'][str(row)]
        return data
    src=d/'source.csv'
    src.write_text("g,x,y\nA,200,0\nA,250,78.4\nB,250,89.6\n",encoding='utf8')
    legacy=dict(chart_type='heatmap',group_col='g',x_col='x',y_col='y')
    explicit=dict(chart_type='heatmap',x_col='x',y_col='g',value_col='y')
    a=chart('legacy',src,legacy)
    b=chart('explicit',src,explicit)
    assert a['heatmap']==b['heatmap'] and a['svg_to_data']==b['svg_to_data']
    assert a['heatmap']['rows']==['A','B'] and a['heatmap']['columns']==['200','250']
    assert a['heatmap']['missing_cells']==[dict(row="B",column="200")]
    assert [v['value'] for v in a['svg_to_data'].values()]==[0,78.4,89.6]
    wide=d/'wide.csv'
    wide.write_text("g,200,250\nA,0,78.4\nB,,89.6\n",encoding='utf8')
    w=chart('wide',wide,dict(chart_type='heatmap',row_col='g'))
    assert len(w["svg_to_data"])==3 and w["heatmap"]["missing_cells"]==a["heatmap"]["missing_cells"]
    bars=chart('sparse',src,dict(legacy,chart_type='stacked_bar'))
    assert bars["legend_bijection_verified"] is True
    assert len(bars['svg_to_data'])==3
    assert {'A','B'} <= {e.text for e in ET.parse(d/'sparse.svg').findall('.//{*}text')}
    with src.open('a',encoding='utf8') as f:
        f.write('A,200,3\n')
    chart('reject',src,legacy,1)
    print('PASS: heatmap coordinates, duplicate guard, missing vs zero, sparse legend, vector IDs and row lineage')
    base=load(ex/f'sample_{engine}_spec.json')
    original=d/'drawing.svg'
    run('render_'+engine,'--spec',ex/f'sample_{engine}_spec.json','--out-svg',original,
        '--out-provenance',d/'prov.json')
    data=ex/('sample_results_data.csv' if ga else 'sample_sensor_data.csv')
    mapped=chart('sample',data,load(ex/'sample_chart_spec.json'))
    if not ga:
        assert len(mapped['svg_to_data'])==6 and len(mapped['data_to_svg'])==18
        first=next(iter(mapped['svg_to_data'].values()))
        assert first['row_indices']==[1,2,3]
        assert math.isclose(first['y'],statistics.mean([18.2,19.1,17.8]))
        assert math.isclose(first['err'],statistics.stdev([18.2,19.1,17.8]))
        labels=[e.text for e in ET.parse(d/'sample.svg').findall('.//{*}text')]
        assert any('°C' in (s or '') for s in labels) and any('%' in (s or '') for s in labels)
        print('PASS: 18 records, six explicit means, sample SD, units')
    else:
        opts=['--source-data',data,'--category-col','group','--value-col','fouling_reduction_pct',
              '--error-col','sd_pct','--strict']
        run('validate_ga','--spec',ex/'sample_ga_spec.json','--out',d/'check.json',*opts)
        mapped_ids=load(d/'check.json')['data_legend_sync']['svg_to_data']
        assert len(mapped_ids)==3 and all(ET.parse(original).find(f".//*[@id='{k}']") is not None for k in mapped_ids)
        base['embedded_bars'][0]['items'][0]['error']=3
        run('validate_ga','--spec',save(d/'bad.json',base),*opts,code=1)
        base['embedded_bars'][0]['items'][0].update(value=0,error=0)
        run('render_ga','--spec',save(d/'zero.json',base),'--out-svg',d/'zero.svg')
        assert float(ET.parse(d/'zero.svg').find(".//*[@id='data-fouling_bars-bar-1']").get("width"))==0
        print('PASS: embedded bar source records, uncertainty mismatch and actual zero-width bar')
    eid='edge-e1' if ga else 'edge-f5'
    rel='data-relation-type' if ga else 'data-flow-type'
    other='edge-e2' if ga else 'edge-f3'
    def get(path,key):
        return ET.parse(path).find(f".//*[@id='{key}']")
    prev=original
    for i,(relation,tag) in enumerate([('inhibits','line'),('activates','polygon')]):
        dest=d/f'edited{i}.svg'
        op={"op":"flip_edge_polarity" if ga or i==0 else "update_flow_type","target_id":eid,"new_flow_type":relation}
        run('edit_'+engine+'_svg','--input-svg',prev,'--ops',save(d/'op.json',[op]),
            '--out-svg',dest,'--out-changelog',d/'changes.json')
        assert get(dest,eid).get(rel)==relation and get(dest,eid+'-marker-end').tag.endswith('}'+tag)
        assert ET.tostring(get(original,other))==ET.tostring(get(dest,other))
        prev=dest
    print('PASS: arrow to T to arrow, neighboring edge preserved')
    def package(label,extra,rc):
        out=d/(label+'.json')
        run('build_result_json','--case-json',save(d/'case.json',{"case_id":"TEST","output_contract":{"required":["case_id","exports"]}}),
            '--editable-source',original,'--export-file',d/'sample.pdf','--out',out,*extra,code=rc)
        assert load(out)['status']==('partial' if rc else 'completed')
    package('ok',[],0)
    package('bad_audit',['--audit-json',save(d/'audit.json',{'overall_status':'FAIL'})],1)
    package('conflict',['--extra-fields-json',save(d/'extra.json',{'case_id':'WRONG'})],1)
    if not ga:
        base['edges'][2]['source_port']='inlet'
        run('validate_apparatus','--spec',save(d/'problem.json',base),'--out',d/'validation.json')
        assert load(d/'validation.json')['review_required']
        package('review',['--validation-json',d/'validation.json'],1)
    print('PASS: incomplete package guard')
    widths=[]
    for n in [2,0]:
        f=d/f'combined{n}'
        run('compose_multipanel','--panel',f'a:{original}','--panel',f"b:{d/'sample.svg'}",'--cols',str(n),
            '--preset','nature_double','--out-svg',f.with_suffix('.svg'),'--out-manifest',d/'manifest.json')
        run('export_and_audit','--svg',f.with_suffix('.svg'),'--out-pdf',f.with_suffix('.pdf'),
            '--out-png',f.with_suffix('.png'),'--out-audit',d/'review.json','--preset','nature_double')
        report=load(d/'review.json')
        pdf=report['checks']['pdf_vector_sanity']
        assert pdf['within_journal_bounds']
        widths.append(pdf['minimum_font_pt'])
        print('PDF',load(d/'manifest.json')['cols'],'columns',pdf['minimum_font_pt'],'pt minimum',report['overall_status'])
    assert widths[-1]>=widths[0]-.01

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as directory:
        test(Path(directory))
