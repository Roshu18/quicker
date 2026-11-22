import comtypes
import comtypes.automation
import comtypes.client

MAX_MEMBERS = 80
INVOKE_PROPERTY_GET = 2
INVOKE_PROPERTY_PUT = 4
INVOKE_PROPERTY_PUT_REFERENCE = 8
MEMBER_KIND_LABELS = {INVOKE_PROPERTY_GET: "get", INVOKE_PROPERTY_PUT: "set", INVOKE_PROPERTY_PUT_REFERENCE: "set"}


def create_object(prog_id: str):
    comtypes.CoInitialize()
    return comtypes.client.CreateObject(prog_id, dynamic=True)


def list_members(com_object, name_filter: str) -> list[str]:
    type_info = com_object._comobj.GetTypeInfo(0)
    attributes = type_info.GetTypeAttr()
    members: dict[str, str] = {}
    for index in range(attributes.cFuncs):
        description = type_info.GetFuncDesc(index)
        names = type_info.GetNames(description.memid, description.cParams + 1)
        name = names[0]
        if name.startswith("_") or name_filter.lower() not in name.lower():
            continue
        kind = MEMBER_KIND_LABELS.get(description.invkind, "call")
        parameters = ",".join(names[1:]) if kind == "call" else ""
        label = f"{name}({parameters})" if kind == "call" else name
        members[name] = f"{label} [{kind}]" if name not in members else members[name].replace("]", f"/{kind}]")
    return list(members.values())[:MAX_MEMBERS]
