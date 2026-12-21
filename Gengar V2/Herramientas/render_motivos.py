import bpy, sys, math
from pathlib import Path
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
from math import pi
args=sys.argv[sys.argv.index('--')+1:]; out=Path(args[0]).resolve(); source=out.parent; out.mkdir(parents=True,exist_ok=True)
bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
sc=bpy.context.scene; sc.render.engine='CYCLES'; sc.cycles.samples=16;sc.cycles.use_denoising=True
sc.render.threads_mode='FIXED';sc.render.threads=4;sc.render.resolution_percentage=100
sc.render.image_settings.file_format='JPEG';sc.render.image_settings.quality=92
sc.view_settings.view_transform='AgX';bpy.context.preferences.filepaths.save_version=0
w=bpy.data.worlds.new('Estudio');w.use_nodes=True;sc.world=w
w.node_tree.nodes['Background'].inputs[0].default_value=(.45,.44,.58,1)
w.node_tree.nodes['Background'].inputs[1].default_value=.08
def material(n,c,r,grain=False):
    m=bpy.data.materials.new(n);m.diffuse_color=(*c,1);m.use_nodes=True
    ns=m.node_tree.nodes;l=m.node_tree.links;bs=ns.get('Principled BSDF')
    bs.inputs['Base Color'].default_value=(*c,1);bs.inputs['Roughness'].default_value=r
    if grain:
        uv=ns.new('ShaderNodeTexCoord');no=ns.new('ShaderNodeTexNoise');no.inputs['Scale'].default_value=320;no.inputs['Detail'].default_value=2
        l.new(uv.outputs['Object'],no.inputs[0]);b=ns.new('ShaderNodeBump');b.inputs['Strength'].default_value=.25;b.inputs['Distance'].default_value=.00011;l.new(no.outputs['Fac'],b.inputs['Height']);l.new(b.outputs['Normal'],bs.inputs['Normal'])
    return m
purple=material('PLA violeta',(.115,.052,.222),.42,True)
insertmat=material('PLA lavanda oscuro',(.20,.106,.328),.49,True)
wallmat=material('Revoque cálido',(.52,.48,.46),.76,True)
grey=material('Aluminio mate del módulo LED',(.65,.66,.65),.44,True)
white=material('Símbolos blancos impresos',(.84,.82,.77),.5)
fr4=material('Máscara blanca de la placa',(.70,.70,.62),.50)
metal=material('Metálico terminales y soldadura',(.47,.52,.55),.25)
metal.node_tree.nodes.get('Principled BSDF').inputs['Metallic'].default_value=.78
black=material('Aislación oscura',(.018,.014,.028),.47)
red=material('Tecla roja',(.47,.024,.035),.40)
amber=material('LED ámbar',(.85,.48,.12),.27)
root=bpy.data.objects.new('Montaje orientable',None);sc.collection.objects.link(root)
trayref=bpy.data.objects.new('Cartucho y electrónica',None);sc.collection.objects.link(trayref);trayref.parent=root
def stl(n,p,m,parent):
    bpy.ops.wm.stl_import(filepath=str(p));o=bpy.context.object;o.name=n;o.scale=(.001,)*3
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.parent=parent;o.data.materials.append(m);return o
def plane_box(n,xyz,size,m,par=None,bev=0):
    bpy.ops.mesh.primitive_cube_add(size=1,location=xyz);o=bpy.context.object;o.name=n
    o.dimensions=size;bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    o.data.materials.append(m);o.parent=par
    if bev:
        b=o.modifiers.new('Esquinas suaves','BEVEL');b.width=bev;b.segments=3
        o.modifiers.new('Normales','WEIGHTED_NORMAL')
    return o
def cyl(n,r,h,z,m,par):
    bpy.ops.mesh.primitive_cylinder_add(vertices=72,radius=r*.001,depth=h*.001,location=(0,0,z*.001));o=bpy.context.object
    o.name=n;o.data.materials.append(m);o.parent=par
    for p in o.data.polygons:p.use_smooth=True
    return o
def wire(n,points):
    c=bpy.data.curves.new(n,'CURVE');c.dimensions='3D';c.bevel_depth=.00055;c.bevel_resolution=4
    s=c.splines.new('BEZIER');s.bezier_points.add(len(points)-1)
    for b,p in zip(s.bezier_points,points):
        b.co=Vector(p)*.001;b.handle_left_type='AUTO';b.handle_right_type='AUTO'
    o=bpy.data.objects.new(n,c);sc.collection.objects.link(o);o.data.materials.append(black);o.parent=trayref
def look(o,p):o.rotation_euler=(Vector(p)-o.location).to_track_quat('-Z','Y').to_euler()
def area(n,p,t,energy,size,col):
    d=bpy.data.lights.new(n,'AREA');d.energy=energy;d.shape='DISK';d.size=size;d.color=col
    o=bpy.data.objects.new(n,d);sc.collection.objects.link(o);o.location=p;look(o,t);return o
def cam(n,p,t,lens):
    d=bpy.data.cameras.new(n);d.lens=lens;d.clip_start=.004
    o=bpy.data.objects.new(n,d);sc.collection.objects.link(o);o.location=p;look(o,t);sc.camera=o;return o
def render(name,x,y):
    sc.render.resolution_x=x;sc.render.resolution_y=y;sc.render.filepath=str(out/name)
    bpy.ops.render.render(write_still=True)
shell=stl('Paredes reales y base de 1 mm',source/'01 - Paredes V2 y placa para colgar.stl',purple,root)
drawer=stl('Cajón Fusion + pasacable + grabado',source/'02 - Gengar V2 - CAJON con SEIS VOLUTAS y MARCO DOBLE.stl',insertmat,trayref)

def traced(n,points,rad,m,par,closed=False):
    c=bpy.data.curves.new(n,'CURVE')
    c.dimensions='3D';c.bevel_depth=rad;c.bevel_resolution=4
    lin=c.splines.new('POLY');lin.points.add(len(points)-1)
    for p,xyz in zip(lin.points,points): p.co=(*xyz,1)
    lin.use_cyclic_u=closed
    ob=bpy.data.objects.new(n,c);sc.collection.objects.link(ob)
    ob.data.materials.append(m);ob.parent=par;return ob

def led_star(name,z,thickness,material):
    # Six flat wings and concave reliefs, following the Messi lamp's bare star PCB.
    contour=[]
    for k in range(6):
        for dt,r in [(-30,7.1),(-20,7.25),(-13,9.8),(-7,10.45),(7,10.45),(13,9.8),(20,7.25)]:
            theta=math.radians(60*k+dt+20);contour.append((r*.001*math.cos(theta),r*.001*math.sin(theta)))
    n=len(contour)
    verts=[(x,y,.001*h) for h in (z-thickness/2,z+thickness/2) for x,y in contour]
    faces=[tuple(reversed(range(n))),tuple(range(n,2*n))]
    faces.extend((i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n))
    me=bpy.data.meshes.new(name);me.from_pydata(verts,[],faces);me.update()
    obj=bpy.data.objects.new(name,me);sc.collection.objects.link(obj);obj.parent=trayref;obj.data.materials.append(material)
    bevel=obj.modifiers.new('Canto de la placa','BEVEL');bevel.width=.00016;bevel.segments=3
    obj.modifiers.new('Normales','WEIGHTED_NORMAL')
    return obj

# Black snap-in rectangular bezel, shown seated against the tray inside the shell's window.
body=plane_box('Cuerpo negro de encastre',(.0529,-.044,.0132),(.0132,.0148,.0099),black,trayref,.00055)
rim=plane_box('Marco negro del basculante',(.0613,-.044,.0132),(.0030,.0185,.01245),black,trayref,.00078)
recess=plane_box('Canal negro del balancín',(.06272,-.044,.0132),(.00065,.0165,.01025),black,trayref,.00029)
pivot=bpy.data.objects.new('Pivote de la tecla',None);sc.collection.objects.link(pivot);pivot.parent=trayref
pivot.location=(.06342,-.044,.0132);pivot.rotation_euler.z=math.radians(9)
rocker=plane_box('Tecla basculante roja',(0,0,0),(.0027,.01535,.00935),red,pivot,.00073)
# Reading from the external right side: dash on the camera-left half, O on the right.
traced('Encendido –',[(.00134,-.0051,0),(.00134,-.0029,0)],.00020,white,pivot)
traced('Apagado O',[ (.00134,.00382+.00122*math.cos(2*pi*i/36),.00122*math.sin(2*pi*i/36)) for i in range(36)],.00020,white,pivot,True)
for y in (-.048,-.040):
    plane_box('Terminal plano del interruptor',(.0440,y,.0132),(.0055,.0020,.00050),metal,trayref,.00010)

# Thin star-shaped board, bare aluminum to the viewer; only the LED chip faces the wall.
led_star('Placa estrella de aluminio',89.20,1.45,grey)
led_star('Cara inferior blanca del PCB',88.43,.10,fr4)
plane_box('Base pequeña del diodo', (0,0,.08785),(.0040,.0040,.0012),fr4,trayref,.00020)
cyl('Domo del emisor hacia la pared',1.36,.55,87.0,amber,trayref)
for side in (-1,1):
    wire('Conductor negro corto del LED',[(side*1.18,-.32,69.2),(side*1.68,-.32,74.8),(side*2.68,-.25,82.2),(side*4.25,-.23,88.28)])
    plane_box('Punto de soldadura', (side*.00425,-.00023,.08825),(.0015,.0011,.00045),metal,trayref,.00014)
# Wall plane is z=0 in STL/optics, y=0 in this room. 87 mm from the hanging plate.
wall=plane_box('Pared', (0,.020,0),(2.7,.04,2.3),wallmat)
root.rotation_euler.x=pi/2
d=bpy.data.lights.new('Emisor a 87 mm desde la pared','POINT');d.energy=9;d.color=(1,.64,.36);d.shadow_soft_size=.00067
ls=bpy.data.objects.new(d.name,d);sc.collection.objects.link(ls);ls.location=(0,-.087,0)
key=area('Luz ambiente',(-.45,-.64,.5),(0,0,0),4.6,.72,(1,.83,.69))
fill=area('Relleno',(.5,-.52,.08),(0,0,0),1.5,.58,(.61,.71,1))

# Near frontal perspective from further away with fixed orthographic framing.
c=cam('Encuadre a escala',(.177,-1.87,.126),(.037,0,.026),55)
c.data.type='ORTHO';c.data.ortho_scale=.940
# Desaturated cast, dim room and a touch of cooler photographic LED like the real example.
d.color=(.86,.905,1);d.energy=7.0;d.shadow_soft_size=.001
key.data.energy=1.7;key.data.color=(1,.91,.79)
fill.data.energy=.95
sc.world.node_tree.nodes['Background'].inputs[1].default_value=.075
sc.view_settings.exposure=-.05
sc.cycles.samples=20
sc.render.resolution_x=1080;sc.render.resolution_y=1400
bpy.context.view_layer.update()
def project(x,z):
    q=world_to_camera_view(sc,c,Vector((x,0,z)))
    return [round(q.x*1080,1),round((1-q.y)*1400,1)]
# Both physical-size guide rectangles lie on the identical wall plane.
print('WALL PLANE SHELL PX',project(-.063,-.078),project(.063,.078))
scale=.600/431
print('WALL PLANE SHADOW PX',project(-164*scale,-192*scale),project(258*scale,238*scale))
bpy.ops.wm.save_as_mainfile(filepath=str(out/'Gengar V2 con motivos - escena.blend'))
render('Gengar V2 con motivos - encendida a escala.jpg',1080,1400)

# Inspection image of the STL engraving, unlit with a grazing key.
ls.hide_render=True
key.location=(-.19,-.15,.19);look(key,(0,-.014,.01));key.data.size=.145; key.data.energy=5.5
fill.location=(.20,-.26,.11);look(fill,(0,-.012,0));fill.data.size=.26; fill.data.energy=2.0
cam('Detalle del grabado de las dos piezas',(.22,-.39,.078),(.004,-.036,.000),67)
render('Gengar V2 con motivos - detalle del grabado.jpg',1000,1000)


