"""Generated fictional source shape for import and browser acceptance."""
import json


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def fixture(root, *, key=100, year=2025):
    prefix=f"{year}-Fictional Grand Prix-Race"
    write(root/"session_info.json",{
        "t0_date":f"{year}-01-01T12:00:00",
        "session_status":{"Time":[0,180],"Status":["Started","Ends"]},
        "session_info":{"Key":key,"Name":"Race","Meeting":{"Key":key+1,
            "Name":"Fictional Grand Prix","Circuit":{"Key":300}}}})
    write(root/"drivers.json",{"drivers":[{"driver":"AAA","dn":"11"},{"driver":"BBB","dn":"22"}]})
    for code,number in (("AAA","11"),("BBB","22")):
        write(root/code/"laptimes.json",{"lap":[1,2,3],"drv":[code]*3,"dNum":[number]*3,
            "lST":[0,60,None],"sesT":[60,120,None]})
        for lap in (1,2):
            write(root/code/f"{lap}_tel.json",{"tel":{
                "dataKey":f"{prefix}-{code}-{lap}","time":[-.1,0,.25,2],
                "speed":[120,130,None,140],"throttle":[0,40,"None",80],
                "gear":[3,3,4,4],"rpm":[5000,5200,5300,5500],"brake":[1,0,None,0],
                "x":[0,1,2,3],"y":[0,1,2,3],"z":[None,0,0,0],
                "Source":["merged"]*4,"Date":["not verified"]*4}})
    return root


def change(path, **updates):
    obj=json.loads(path.read_text())
    obj["tel"].update(updates)
    write(path,obj)


ENV={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE":"fictional authorized local test"}
