"""What a directory reads to learn what Cardume's SCIM service does (RFC 7643, sections 5 to 7)."""

from .protocolo import GRUPO, USUARIO

CONFIGURACAO = "urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"
TIPO = "urn:ietf:params:scim:schemas:core:2.0:ResourceType"
ESQUEMA = "urn:ietf:params:scim:schemas:core:2.0:Schema"
DOCUMENTACAO = "https://github.com/isaquepires/cardume/blob/main/docs/SCIM.md"
MAXIMO_POR_PAGINA = 200


def _atributo(nome, descricao, tipo="string", **mudancas):
    atributo = {
        "name": nome,
        "type": tipo,
        "multiValued": False,
        "description": descricao,
        "required": False,
        "mutability": "readWrite",
        "returned": "default",
    }
    if tipo == "string":
        atributo |= {"caseExact": False, "uniqueness": "none"}
    return atributo | mudancas


ESQUEMAS = {
    USUARIO: {
        "name": "User",
        "description": "A person of the organization",
        "attributes": [
            _atributo("userName", "The name the person has in the directory", required=True, uniqueness="server"),
            _atributo("displayName", "The person's name"),
            _atributo(
                "name",
                "The parts of the person's name",
                "complex",
                subAttributes=[
                    _atributo("formatted", "The full name"),
                    _atributo("givenName", "The first name"),
                    _atributo("familyName", "The last name"),
                ],
            ),
            _atributo(
                "emails",
                "The person's addresses; one of them, or userName, must be in a domain the organization confirmed",
                "complex",
                multiValued=True,
                subAttributes=[
                    _atributo("value", "The address"),
                    _atributo("type", "What the address is for", canonicalValues=["work", "home", "other"]),
                    _atributo("primary", "Whether it is the main one", "boolean"),
                ],
            ),
            _atributo("active", "Whether the person is in the organization", "boolean"),
        ],
    },
    GRUPO: {
        "name": "Group",
        "description": "A group of people, which an admin may tie to an access profile",
        "attributes": [
            _atributo("displayName", "The group's name", required=True, uniqueness="server"),
            _atributo(
                "members",
                "The people in the group",
                "complex",
                multiValued=True,
                subAttributes=[
                    _atributo("value", "The person's id", mutability="immutable"),
                    _atributo("display", "The person's name", mutability="readOnly"),
                    _atributo(
                        "$ref", "The person's address", "reference", mutability="immutable", referenceTypes=["User"]
                    ),
                    _atributo("type", "Always a person", mutability="immutable", canonicalValues=["User"]),
                ],
            ),
        ],
    },
}
TIPOS = {
    "User": {"name": "User", "description": "People", "endpoint": "/Users", "schema": USUARIO},
    "Group": {"name": "Group", "description": "Groups", "endpoint": "/Groups", "schema": GRUPO},
}


def configuracao():
    return {
        "schemas": [CONFIGURACAO],
        "documentationUri": DOCUMENTACAO,
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 0, "maxPayloadSize": 0},
        "filter": {"supported": True, "maxResults": MAXIMO_POR_PAGINA},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        "etag": {"supported": False},
        "authenticationSchemes": [
            {
                "type": "oauthbearertoken",
                "name": "Bearer token",
                "description": "The key an admin makes in Cardume, in the Authorization header",
                "primary": True,
            }
        ],
    }


def tipo(nome):
    return {"schemas": [TIPO], "id": nome, **TIPOS[nome]}


def esquema(urn):
    return {"schemas": [ESQUEMA], "id": urn, **ESQUEMAS[urn]}
