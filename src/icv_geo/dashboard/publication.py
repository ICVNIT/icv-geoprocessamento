"""Delivery of processed versions only; failures preserve the local result."""
from ..database import engine_from_url, publish_version, identifier
from .service import read_layer, fingerprint, now
from ..database_history import publish_history, HistoryError
from .publication_target import target, history_metadata


def send(catalog, record, connection, *, version_id=None, table=None, schema=None):
    if not record["versions"]:
        raise ValueError("Processe uma versão antes de enviar ao PostgreSQL.")
    version = next((v for v in record["versions"] if v["id"] == version_id), None) if version_id else record["versions"][-1]
    if version is None:
        raise ValueError("Versão não encontrada.")
    destination = target(record, version)
    table = (table or '').strip() or destination['view']
    schema = (schema or '').strip() or destination['schema']
    identifier(table)
    identifier(schema)
    version["publication"] = dict(status="pending", table=table, schema=schema,
                                  attempted_at=now(), destination=dict(connection.profile))
    if destination['mode'] == 'history':
        version['publication'].update(mode='history', table=destination['table'], view=table)
    catalog.save(record)
    engine = None
    try:
        path = catalog.resolve(version["path"])
        actual_hash = fingerprint(path)
        if actual_hash != version.get("sha256"):
            raise ValueError("Resultado alterado desde o processamento")
        frame = read_layer(path)
        metadata = history_metadata(record, version) if destination['mode'] == 'history' else None
        engine = engine_from_url(connection.active_url)
        if metadata is not None:
            receipt = publish_history(frame, engine, schema=schema, view=table,
                **{k: destination[k] for k in ('theme','scope','source_key','workflow','level')},
                **metadata, version_id=version['id'], file_hash=actual_hash)
        else:
            receipt = publish_version(frame, engine, table, schema, version["id"], actual_hash)
        version["publication"].update(receipt, status="published", published_at=now(),
                                      original_crs=frame.crs.to_string(),
                                      message="Resultado enviado ao PostgreSQL (EPSG:4674). Áreas calculadas preservadas.")
        record["events"].append(dict(time=now(), action="Resultado enviado ao PostgreSQL",
                                     version_id=version["id"], table=table, schema=schema))
    except HistoryError as error:
        version['publication']['message'] = 'Resultado salvo no acervo; envio pendente. ' + str(error)
    except Exception:
        version["publication"]["message"] = "Resultado salvo no acervo; envio pendente. Confira conexão, permissões, tabela de destino e integridade/geometrias do resultado. Tente novamente sem reprocessar."
    finally:
        if engine is not None:
            engine.dispose()
    catalog.save(record)
    return version["publication"]
