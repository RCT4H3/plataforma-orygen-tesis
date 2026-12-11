import json
import urllib.error
import urllib.parse
import urllib.request
import time
import uuid


MEDIAMTX_API = "http://127.0.0.1:9997"

MANAGED_PREFIX = "orygen_cam_"


def _request(
    method,
    endpoint,
    body=None
):

    url = MEDIAMTX_API + endpoint

    data = None

    headers = {}


    if body is not None:

        data = json.dumps(
            body
        ).encode("utf-8")

        headers[
            "Content-Type"
        ] = "application/json"


    request = urllib.request.Request(
        url=url,
        data=data,
        headers=headers,
        method=method
    )


    try:

        with urllib.request.urlopen(
            request,
            timeout=5
        ) as response:

            content = response.read()

            if not content:
                return None

            return json.loads(
                content.decode("utf-8")
            )


    except urllib.error.HTTPError as error:

        detail = error.read().decode(
            "utf-8",
            errors="replace"
        )

        raise RuntimeError(
            f"MediaMTX HTTP {error.code}: "
            f"{detail}"
        ) from error


    except urllib.error.URLError as error:

        raise RuntimeError(
            "No se pudo conectar con "
            "MediaMTX Control API."
        ) from error


def build_rtsp_url(camera):

    username = camera["username"] or ""
    password = camera["password"] or ""

    credentials = ""

    if username:

        safe_user = urllib.parse.quote(
            username,
            safe=""
        )

        safe_password = urllib.parse.quote(
            password,
            safe=""
        )

        credentials = (
            f"{safe_user}:{safe_password}@"
        )


    rtsp_path = camera["rtsp_path"]

    if not rtsp_path.startswith("/"):
        rtsp_path = "/" + rtsp_path


    return (
        f"rtsp://"
        f"{credentials}"
        f"{camera['ip_address']}:"
        f"{camera['rtsp_port']}"
        f"{rtsp_path}"
    )


def add_camera_path(camera):

    path_name = camera["path_name"]

    source = build_rtsp_url(camera)

    body = {
        "source": source,
        "rtspTransport": "tcp"
    }

    encoded_name = urllib.parse.quote(
        path_name,
        safe=""
    )

    return _request(
        "POST",
        f"/v3/config/paths/add/"
        f"{encoded_name}",
        body
    )


def delete_camera_path(path_name):

    encoded_name = urllib.parse.quote(
        path_name,
        safe=""
    )

    try:

        return _request(
            "DELETE",
            f"/v3/config/paths/delete/"
            f"{encoded_name}"
        )

    except RuntimeError as error:

        # Si no existe, no bloqueamos
        # la sincronización.
        if "404" in str(error):
            return None

        raise


def list_configured_paths():

    result = _request(
        "GET",
        "/v3/config/paths/list"
    )

    if not result:
        return []

    return result.get(
        "items",
        []
    )


def clear_orygen_paths():

    paths = list_configured_paths()

    for path in paths:

        if not path:
            continue

        name = path.get("name", "")

        if name.startswith(
            MANAGED_PREFIX
        ):

            delete_camera_path(name)


def sync_cameras(cameras):

    clear_orygen_paths()

    for camera in cameras:

        if camera["active"]:

            add_camera_path(camera)

def list_runtime_paths():

    result = _request(
        "GET",
        "/v3/paths/list"
    )

    if not result:
        return []

    return result.get(
        "items",
        []
    )


def get_runtime_path_map():

    paths = list_runtime_paths()

    result = {}

    for item in paths:

        name = (
            item.get("name")
            or item.get("confName")
        )

        if not name:
            continue

        result[name] = bool(
            item.get(
                "available",
                False
            )
        )

    return result


def test_camera_connection(
    camera,
    timeout=8
):

    test_path = (
        "orygen_test_"
        + uuid.uuid4().hex[:8]
    )

    temp_camera = {
        "path_name":
            test_path,

        "ip_address":
            camera["ip_address"],

        "rtsp_port":
            camera["rtsp_port"],

        "rtsp_path":
            camera["rtsp_path"],

        "username":
            camera.get(
                "username",
                ""
            ),

        "password":
            camera.get(
                "password",
                ""
            )
    }


    source = build_rtsp_url(
        temp_camera
    )


    body = {
        "source":
            source,

        "rtspTransport":
            "tcp",

        # No queremos generar
        # grabaciones durante la prueba.
        "record":
            False
    }


    encoded_name = (
        urllib.parse.quote(
            test_path,
            safe=""
        )
    )


    try:

        _request(
            "POST",
            "/v3/config/paths/add/"
            + encoded_name,
            body
        )


        deadline = (
            time.time()
            + timeout
        )


        while time.time() < deadline:

            paths = (
                get_runtime_path_map()
            )


            if paths.get(
                test_path
            ):

                return (
                    True,
                    "Conexión RTSP correcta."
                )


            time.sleep(
                0.5
            )


        return (
            False,
            "MediaMTX pudo registrar la fuente, "
            "pero el stream no quedó disponible."
        )


    except Exception as error:

        return (
            False,
            str(error)
        )


    finally:

        try:

            delete_camera_path(
                test_path
            )

        except Exception:

            pass