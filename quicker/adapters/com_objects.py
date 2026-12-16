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


BASE_INTERFACES = {"IUnknown", "IDispatch"}


def interface_chain(type_info, depth=0):
    """The interface and the ones it inherits from (WScript.Shell's Run lives in a parent interface)."""
    yield type_info
    if depth > 8:
        return
    for index in range(type_info.GetTypeAttr().cImplTypes):
        try:
            parent = type_info.GetRefTypeInfo(type_info.GetRefTypeOfImplType(index))
        except comtypes.COMError:
            continue
        if parent.GetDocumentation(-1)[0] not in BASE_INTERFACES:
            yield from interface_chain(parent, depth + 1)


def list_members(com_object, name_filter: str) -> list[str]:
    members: dict[str, str] = {}
    for type_info in interface_chain(com_object._comobj.GetTypeInfo(0)):
        for index in range(type_info.GetTypeAttr().cFuncs):
            description = type_info.GetFuncDesc(index)
            names = type_info.GetNames(description.memid, description.cParams + 1)
            name = names[0]
            if name.startswith("_") or name_filter.lower() not in name.lower():
                continue
            kind = MEMBER_KIND_LABELS.get(description.invkind, "call")
            parameters = ",".join(names[1:]) if kind == "call" else ""
            label = f"{name}({parameters})" if kind == "call" else name
            if name not in members:
                members[name] = f"{label} [{kind}]"
            elif kind not in members[name]:
                members[name] = members[name].replace("]", f"/{kind}]")
    return list(members.values())[:MAX_MEMBERS]
