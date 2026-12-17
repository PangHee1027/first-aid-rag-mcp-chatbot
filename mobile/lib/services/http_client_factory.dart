import 'package:http/http.dart' as http;

import 'http_client_factory_io.dart'
    if (dart.library.js_interop) 'http_client_factory_web.dart';

/// 플랫폼별 최적 HTTP 클라이언트 생성 (Web: FetchClient 실시간 SSE 스트리밍, Mobile/VM: http.Client).
http.Client createStreamingHttpClient() => createPlatformHttpClient();
