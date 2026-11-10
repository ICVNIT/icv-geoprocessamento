"""Delivery of processed versions only; failures preserve the local result."""
from ..database import engine_from_url, publish_version, identifier
from .service import read_layer, fingerprint, now


def send(catalog, record, connection, *, version_id=None, table=None, schema=None):
    if not record["versions"]:
        raise ValueError("Processe uma versão antes de enviar ao PostgreSQL.")
    version = next((v for v in record["versions"] if v["id"] == version_id), None) if version_id else record["versions"][-1]
    if version is None:
        raise ValueError("Versão não encontrada.")
    previous = version.get("publication", {})
    table = table or previous.get("table") or f"icv_{record['uf'].lower()}_{version['id']}"
    schema = schema or previous.get("schema") or "public"
    identifier(table)
    identifier(schema)
    version["publication"] = dict(status="pending", table=table, schema=schema,
                                  attempted_at=now(), destination=dict(connection.profile))
    catalog.save(record)
    engine = None
    try:
        path = catalog.resolve(version["path"])
        actual_hash = fingerprint(path)
        if actual_hash != version.get("sha256"):
            raise ValueError("Resultado alterado desde o processamento")
        frame = read_layer(path)
        engine = engine_from_url(connection.active_url)
        receipt = publish_version(frame, engine, table, schema, version["id"], actual_hash)
        version["publication"].update(receipt, status="published", published_at=now(),
                                      original_crs=frame.crs.to_string(),
                                      message="Resultado enviado ao PostgreSQL (EPSG:4674). Áreas calculadas preservadas.")
        record["events"].append(dict(time=now(), action="Resultado enviado ao PostgreSQL",
                                     version_id=version["id"], table=table, schema=schema))
    except Exception:
        version["publication"]["message"] = "Resultado salvo no acervo; envio pendente. Confira conexão, permissões, tabela de destino e integridade/geometrias do resultado. Tente novamente sem reprocessar."
    finally:
        if engine is not None:
            engine.dispose()
    catalog.save(record)
    return version["publication"]
