import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_map/flutter_map.dart';
import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import '../models/models.dart';
import '../services/api_client.dart';
import '../theme/first_aid_tokens.dart';
import '../widgets/common_widgets.dart';

/// 지도 마커 선택 상태를 표현하는 모델(응급실 또는 AED).
class _SelectedMapPin {
  const _SelectedMapPin.er(this.er) : aed = null;
  const _SelectedMapPin.aed(this.aed) : er = null;

  final EmergencyRoomItem? er;
  final AedItem? aed;

  bool get isAed => aed != null;

  String get id => isAed
      ? 'aed:${aed!.org}:${aed!.place}:${aed!.lat}:${aed!.lon}'
      : 'er:${er!.name}:${er!.lat}:${er!.lon}';
}

/// Tab 3: 실제 OpenStreetMap 지도 + 클릭 가능한 응급실·AED 마커 + 상세 팝업 카드.
class FacilitiesScreen extends StatefulWidget {
  const FacilitiesScreen({
    super.key,
    required this.apiClient,
    this.enableMapTiles = true,
  });

  final FirstAidApiClient apiClient;
  final bool enableMapTiles;

  @override
  State<FacilitiesScreen> createState() => _FacilitiesScreenState();
}

class _FacilitiesScreenState extends State<FacilitiesScreen>
    with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  static const List<String> _sidoList = [
    '서울특별시',
    '경기도',
    '인천광역시',
    '부산광역시',
    '대구광역시',
    '광주광역시',
    '대전광역시',
    '울산광역시',
    '세종특별자치시',
    '강원특별자치도',
    '충청북도',
    '충청남도',
    '전북특별자치도',
    '전라남도',
    '경상북도',
    '경상남도',
    '제주특별자치도',
  ];

  static const Map<String, (double, double)> _presetCoords = {
    '강남역 (서울 강남구)': (37.4979, 127.0276),
    '서울역 (서울 중구)': (37.5547, 126.9707),
    '수원역 (경기 수원시)': (37.2659, 127.0001),
    '부산역 (부산 동구)': (35.1152, 129.0422),
    '제주공항 (제주 제주시)': (33.5104, 126.4914),
  };

  final MapController _mapController = MapController();
  final GlobalKey _mapWidgetKey = GlobalKey();
  int _tileReloadEpoch = 0;

  bool _showAedTab = false;
  bool _isLoading = false;
  String? _errorMsg;
  String _locationLabel = '강남역 (GPS 기본 위치)';
  String _selectedSido = '서울특별시';
  LatLng _mapCenter = const LatLng(37.4979, 127.0276);
  double _mapZoom = 15.4;
  NearbyFacilitiesResult? _result;
  _SelectedMapPin? _selectedPin;

  @override
  void initState() {
    super.initState();
    _loadByGps(37.4979, 127.0276, label: '강남역 (GPS 기본 위치)');
  }

  void _safeMoveMap(LatLng target, double zoom) {
    _mapCenter = target;
    _mapZoom = zoom;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      try {
        _mapController.move(target, zoom);
      } catch (_) {
        // 지도가 아직 첫 레이아웃 전이면 initialCenter가 적용됨
      }
    });
  }

  Future<void> _loadByGps(double lat, double lon, {required String label}) async {
    setState(() {
      _isLoading = true;
      _errorMsg = null;
      _selectedPin = null;
      _locationLabel = label;
    });
    _safeMoveMap(LatLng(lat, lon), _showAedTab ? 16.8 : 15.2);

    try {
      final res = await widget.apiClient.fetchNearbyFacilities(
        lat: lat,
        lon: lon,
        limit: 8,
      );
      if (!mounted) return;
      setState(() {
        _result = res;
        _selectedSido = res.sido;
        _isLoading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isLoading = false;
        _errorMsg =
            '응급실·AED 정보를 불러오지 못했습니다.\nFastAPI 서버(${widget.apiClient.baseUrl}) 실행 상태를 확인해 주세요.';
      });
    }
  }

  Future<void> _loadByRegion(String sido, {String? sigungu}) async {
    setState(() {
      _isLoading = true;
      _errorMsg = null;
      _selectedPin = null;
      _selectedSido = sido;
      _locationLabel =
          sigungu != null && sigungu.isNotEmpty ? '$sido · $sigungu' : sido;
    });
    try {
      final res = await widget.apiClient.fetchNearbyFacilities(
        sido: sido,
        sigungu: sigungu,
        limit: 8,
      );
      if (!mounted) return;
      LatLng? firstCoord;
      if (!_showAedTab) {
        for (final er in res.emergencyRooms) {
          if (er.lat != null && er.lon != null) {
            firstCoord = LatLng(er.lat!, er.lon!);
            break;
          }
        }
      }
      if (firstCoord == null) {
        for (final aed in res.aeds) {
          if (aed.lat != null && aed.lon != null) {
            firstCoord = LatLng(aed.lat!, aed.lon!);
            break;
          }
        }
      }
      setState(() {
        _result = res;
        _isLoading = false;
      });
      if (firstCoord != null) {
        _safeMoveMap(firstCoord, 14.2);
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isLoading = false;
        _errorMsg = '행정구역 응급실·AED 정보를 불러오지 못했습니다.';
      });
    }
  }

  Future<void> _detectCurrentGps() async {
    setState(() => _isLoading = true);
    try {
      final serviceEnabled = await Geolocator.isLocationServiceEnabled();
      if (!serviceEnabled) {
        if (!mounted) return;
        setState(() => _isLoading = false);
        _openLocationPickerSheet(
          gpsMessage: '휴대폰의 위치(GPS)가 꺼져 있어요. 켜거나 지역을 선택해 주세요.',
          showLocationSettingsButton: !kIsWeb,
        );
        return;
      }

      LocationPermission permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied) {
        if (!mounted) return;
        setState(() => _isLoading = false);
        _openLocationPickerSheet(
          gpsMessage: '위치 권한이 허용되지 않았어요. 다시 허용하거나 지역을 선택해 주세요.',
        );
        return;
      }
      if (permission == LocationPermission.deniedForever) {
        if (!mounted) return;
        setState(() => _isLoading = false);
        _openLocationPickerSheet(
          gpsMessage: '위치 권한이 영구 거부되어 있어요. 앱 설정에서 위치 권한을 켜주세요.',
          showAppSettingsButton: !kIsWeb,
        );
        return;
      }

      Position? pos;
      bool usedLastKnown = false;
      try {
        pos = await Geolocator.getCurrentPosition(
          locationSettings: const LocationSettings(
            accuracy: LocationAccuracy.low,
            timeLimit: Duration(seconds: 10),
          ),
        );
      } catch (_) {
        if (!kIsWeb) {
          try {
            pos = await Geolocator.getLastKnownPosition();
            usedLastKnown = pos != null;
          } catch (_) {
            pos = null;
          }
        }
      }

      if (pos == null) {
        if (!mounted) return;
        setState(() => _isLoading = false);
        _openLocationPickerSheet(
          gpsMessage: kIsWeb
              ? '브라우저 보안 설정(비-HTTPS) 또는 신호 문제로 현위치를 가져올 수 없어요. 아래에서 지역을 선택해 주세요.'
              : '실내 등에서 GPS 신호가 약해 위치를 잡지 못했어요. 아래에서 지역을 선택해 주세요.',
        );
        return;
      }

      await _loadByGps(
        pos.latitude,
        pos.longitude,
        label: usedLastKnown
            ? '현위치 (${pos.latitude.toStringAsFixed(4)}, ${pos.longitude.toStringAsFixed(4)})'
            : '현위치 GPS (${pos.latitude.toStringAsFixed(4)}, ${pos.longitude.toStringAsFixed(4)})',
      );
    } catch (_) {
      if (!mounted) return;
      setState(() => _isLoading = false);
      _openLocationPickerSheet(
        gpsMessage: '현위치를 확인하지 못했어요. 아래에서 지역을 직접 선택해 주세요.',
        showAppSettingsButton: !kIsWeb,
      );
    }
  }

  void _selectErPin(EmergencyRoomItem item, {bool panMap = true}) {
    setState(() {
      _selectedPin = _SelectedMapPin.er(item);
    });
    if (panMap && item.lat != null && item.lon != null) {
      _safeMoveMap(LatLng(item.lat!, item.lon!), 15.8);
    }
  }

  void _selectAedPin(AedItem item, {bool panMap = true}) {
    setState(() {
      _selectedPin = _SelectedMapPin.aed(item);
    });
    if (panMap && item.lat != null && item.lon != null) {
      _safeMoveMap(LatLng(item.lat!, item.lon!), 17.2);
    }
  }

  void _openLocationPickerSheet({
    String? gpsMessage,
    bool showLocationSettingsButton = false,
    bool showAppSettingsButton = false,
  }) {
    final sigunguCtrl = TextEditingController();
    String tempSido = _selectedSido;

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (context) {
        return StatefulBuilder(
          builder: (context, setModalState) {
            return Padding(
              padding: EdgeInsets.fromLTRB(
                20,
                16,
                20,
                22 + MediaQuery.of(context).viewInsets.bottom,
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Center(
                    child: Container(
                      width: 36,
                      height: 4,
                      margin: const EdgeInsets.only(bottom: 14),
                      decoration: BoxDecoration(
                        color: FirstAidTokens.borderDefault,
                        borderRadius: BorderRadius.circular(99),
                      ),
                    ),
                  ),
                  const Text(
                    '조회 위치 선택',
                    style: TextStyle(fontSize: 21, fontWeight: FontWeight.w700),
                  ),
                  if (gpsMessage != null) ...[
                    const SizedBox(height: 10),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: FirstAidTokens.urgentAmberSoft,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            gpsMessage,
                            style: const TextStyle(
                              fontSize: 15.5,
                              height: 1.4,
                              fontWeight: FontWeight.w600,
                              color: Color(0xFFD9480F),
                            ),
                          ),
                          if (showLocationSettingsButton || showAppSettingsButton) ...[
                            const SizedBox(height: 10),
                            FilledButton(
                              onPressed: () {
                                Navigator.pop(context);
                                if (showLocationSettingsButton) {
                                  Geolocator.openLocationSettings();
                                } else {
                                  Geolocator.openAppSettings();
                                }
                              },
                              style: FilledButton.styleFrom(
                                backgroundColor: const Color(0xFFD9480F),
                                foregroundColor: Colors.white,
                                elevation: 0,
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(12),
                                ),
                              ),
                              child: Text(
                                showLocationSettingsButton
                                    ? '휴대폰 위치 설정 열기'
                                    : '앱 위치 권한 설정 열기',
                                style: const TextStyle(
                                  fontSize: 15.5,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ],
                  const SizedBox(height: 14),
                  const Text(
                    '빠른 위치 선택',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: _presetCoords.entries.map((entry) {
                      return ActionChip(
                        label: Text(entry.key),
                        labelStyle: const TextStyle(
                          fontSize: 15,
                          fontWeight: FontWeight.w600,
                        ),
                        onPressed: () {
                          Navigator.pop(context);
                          final (lat, lon) = entry.value;
                          _loadByGps(lat, lon, label: entry.key);
                        },
                      );
                    }).toList(),
                  ),
                  const Divider(height: 24),
                  const Text(
                    '행정구역 조회',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: DropdownButtonFormField<String>(
                          initialValue: _sidoList.contains(tempSido)
                              ? tempSido
                              : _sidoList.first,
                          isDense: true,
                          decoration: const InputDecoration(
                            labelText: '시·도',
                            border: OutlineInputBorder(),
                          ),
                          items: _sidoList
                              .map(
                                (s) => DropdownMenuItem(
                                  value: s,
                                  child: Text(s, style: const TextStyle(fontSize: 15)),
                                ),
                              )
                              .toList(),
                          onChanged: (val) {
                            if (val != null) setModalState(() => tempSido = val);
                          },
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: TextField(
                          controller: sigunguCtrl,
                          style: const TextStyle(fontSize: 15),
                          decoration: const InputDecoration(
                            labelText: '시·군·구 (선택)',
                            hintText: '예: 강남구',
                            isDense: true,
                            border: OutlineInputBorder(),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  SizedBox(
                    width: double.infinity,
                    height: 52,
                    child: FilledButton(
                      onPressed: () {
                        Navigator.pop(context);
                        _loadByRegion(tempSido, sigungu: sigunguCtrl.text.trim());
                      },
                      style: FilledButton.styleFrom(
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(14),
                        ),
                      ),
                      child: const Text(
                        '행정구역으로 조회',
                        style: TextStyle(fontSize: 17.5, fontWeight: FontWeight.w700),
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        );
      },
    );
  }

  String _formatDistance(double? km, int? meters) {
    if (meters != null && meters < 1000) return '${meters}m';
    if (km != null) return '${km.toStringAsFixed(2)}km';
    return '';
  }

  List<Marker> _buildMarkers(NearbyFacilitiesResult? res) {
    final markers = <Marker>[];

    // 1. 현위치 파란 마커
    final centerLat = res?.centerLat ?? _mapCenter.latitude;
    final centerLon = res?.centerLon ?? _mapCenter.longitude;
    markers.add(
      Marker(
        point: LatLng(centerLat, centerLon),
        width: 30,
        height: 30,
        child: Container(
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: FirstAidTokens.brandBlue.withValues(alpha: 0.20),
          ),
          alignment: Alignment.center,
          child: Container(
            width: 14,
            height: 14,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: FirstAidTokens.brandBlue,
              border: Border.all(color: Colors.white, width: 2.5),
            ),
          ),
        ),
      ),
    );

    if (res == null) return markers;

    // 2. 응급실 빨간 마커 (클릭 가능)
    for (final er in res.emergencyRooms) {
      if (er.lat == null || er.lon == null) continue;
      final pin = _SelectedMapPin.er(er);
      final isSelected = _selectedPin?.id == pin.id;
      final isEmphasized = !_showAedTab || isSelected;
      final size = isSelected ? 40.0 : (isEmphasized ? 32.0 : 24.0);

      markers.add(
        Marker(
          point: LatLng(er.lat!, er.lon!),
          width: size,
          height: size,
          child: GestureDetector(
            key: ValueKey('marker_er_${er.name}'),
            onTap: () => _selectErPin(er),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 160),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: FirstAidTokens.emergencyRed,
                border: Border.all(
                  color: Colors.white,
                  width: isSelected ? 3.0 : 2.0,
                ),
                boxShadow: [
                  BoxShadow(
                    color: FirstAidTokens.emergencyRed
                        .withValues(alpha: isSelected ? 0.55 : 0.28),
                    blurRadius: isSelected ? 10 : 4,
                    offset: const Offset(0, 2),
                  ),
                ],
              ),
              alignment: Alignment.center,
              child: Icon(
                Icons.local_hospital_rounded,
                size: isSelected ? 20 : (isEmphasized ? 16 : 12),
                color: Colors.white,
              ),
            ),
          ),
        ),
      );
    }

    // 3. AED 청록 마커 (클릭 가능)
    for (final aed in res.aeds) {
      if (aed.lat == null || aed.lon == null) continue;
      final pin = _SelectedMapPin.aed(aed);
      final isSelected = _selectedPin?.id == pin.id;
      final isEmphasized = _showAedTab || isSelected;
      final size = isSelected ? 40.0 : (isEmphasized ? 32.0 : 24.0);

      markers.add(
        Marker(
          point: LatLng(aed.lat!, aed.lon!),
          width: size,
          height: size,
          child: GestureDetector(
            key: ValueKey('marker_aed_${aed.org}_${aed.place}'),
            onTap: () => _selectAedPin(aed),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 160),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: FirstAidTokens.safeTeal,
                border: Border.all(
                  color: Colors.white,
                  width: isSelected ? 3.0 : 2.0,
                ),
                boxShadow: [
                  BoxShadow(
                    color: FirstAidTokens.safeTeal
                        .withValues(alpha: isSelected ? 0.55 : 0.28),
                    blurRadius: isSelected ? 10 : 4,
                    offset: const Offset(0, 2),
                  ),
                ],
              ),
              alignment: Alignment.center,
              child: Icon(
                Icons.bolt_rounded,
                size: isSelected ? 21 : (isEmphasized ? 16 : 12),
                color: Colors.white,
              ),
            ),
          ),
        ),
      );
    }

    return markers;
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final res = _result;
    final activeMode = _showAedTab ? res?.aedMode : res?.erMode;

    return Column(
      children: [
        const EmergencyHeaderBar(
          title: '응급실 · AED',
        ),
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 22),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
              // 1. 위치 선택 + 현위치 GPS 버튼
              Row(
                children: [
                  Expanded(
                    child: Material(
                      color: FirstAidTokens.surfaceCard,
                      borderRadius: BorderRadius.circular(16),
                      clipBehavior: Clip.antiAlias,
                      child: InkWell(
                        onTap: () => _openLocationPickerSheet(),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 13,
                          ),
                          child: Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Expanded(
                                child: Text(
                                  _locationLabel,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 17.5,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textPrimary,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 6),
                              const Icon(
                                Icons.keyboard_arrow_down_rounded,
                                size: 20,
                                color: FirstAidTokens.textMuted,
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  SizedBox(
                    height: 52,
                    child: FilledButton.tonalIcon(
                      onPressed: _isLoading ? null : _detectCurrentGps,
                      style: FilledButton.styleFrom(
                        backgroundColor: FirstAidTokens.brandBlueSoft,
                        foregroundColor: FirstAidTokens.brandBlue,
                        elevation: 0,
                        padding: const EdgeInsets.symmetric(horizontal: 16),
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(16),
                        ),
                      ),
                      icon: const Icon(Icons.my_location_rounded, size: 20),
                      label: const Text(
                        '현위치',
                        style: TextStyle(fontSize: 16.5, fontWeight: FontWeight.w700),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),

              // 2. 세그먼트 토글 (응급실 | AED)
              Container(
                padding: const EdgeInsets.all(4),
                decoration: BoxDecoration(
                  color: FirstAidTokens.surfaceSubtle,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Row(
                  children: [
                    _buildSegmentTab(
                      label: '응급실 (${res?.emergencyRooms.length ?? 0})',
                      selected: !_showAedTab,
                      activeColor: FirstAidTokens.emergencyRed,
                      onTap: () {
                        setState(() => _showAedTab = false);
                        if (res?.centerLat != null && res?.centerLon != null) {
                          _safeMoveMap(LatLng(res!.centerLat!, res.centerLon!), 15.2);
                        }
                      },
                    ),
                    _buildSegmentTab(
                      label: 'AED (${res?.aeds.length ?? 0})',
                      selected: _showAedTab,
                      activeColor: FirstAidTokens.safeTeal,
                      onTap: () {
                        setState(() => _showAedTab = true);
                        if (res?.centerLat != null && res?.centerLon != null) {
                          _safeMoveMap(LatLng(res!.centerLat!, res.centerLon!), 16.8);
                        }
                      },
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 14),

              // 3. 실제 인터랙티브 지도 (OpenStreetMap + 클릭 가능한 응급실/AED 마커)
              _buildRealInteractiveMap(res),

              // 4. 지도에서 점(마커)을 클릭했을 때 즉시 표시되는 상세 정보 카드
              if (_selectedPin != null) ...[
                const SizedBox(height: 12),
                _buildSelectedPinInfoCard(_selectedPin!),
              ],

              const SizedBox(height: 18),

              // 5. 목록 헤더 + 실시간 상태 배지
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    _showAedTab ? '가까운 AED' : '가까운 응급실',
                    style: const TextStyle(
                      fontSize: 21,
                      fontWeight: FontWeight.w700,
                      color: FirstAidTokens.textPrimary,
                      letterSpacing: -0.4,
                    ),
                  ),
                  if (activeMode != null)
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 5,
                      ),
                      decoration: BoxDecoration(
                        color: activeMode == 'live_openapi'
                            ? FirstAidTokens.safeTealSoft
                            : FirstAidTokens.surfaceCard,
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Text(
                        activeMode == 'live_openapi' ? '● 실시간' : '기준 정보',
                        style: TextStyle(
                          fontSize: 14.5,
                          fontWeight: FontWeight.w700,
                          color: activeMode == 'live_openapi'
                              ? FirstAidTokens.safeTeal
                              : FirstAidTokens.textMuted,
                        ),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 10),

              if (_isLoading)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 28),
                  child: Center(child: CircularProgressIndicator()),
                )
              else if (_errorMsg != null)
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.emergencyRedSoft,
                    borderRadius: BorderRadius.circular(16),
                  ),
                  child: Text(
                    _errorMsg!,
                    style: const TextStyle(
                      fontSize: 13.5,
                      color: FirstAidTokens.emergencyRed,
                    ),
                  ),
                )
              else if (res != null) ...[
                if (!_showAedTab)
                  ...res.emergencyRooms.asMap().entries.map(
                        (e) => _buildErCard(
                          e.value,
                          featured: e.key == 0,
                          selected: _selectedPin?.id ==
                              _SelectedMapPin.er(e.value).id,
                        ),
                      )
                else
                  ...res.aeds.asMap().entries.map(
                        (e) => _buildAedCard(
                          e.value,
                          featured: e.key == 0,
                          selected: _selectedPin?.id ==
                              _SelectedMapPin.aed(e.value).id,
                        ),
                      ),
              ],
            ],
          ),
          ),
        ),
      ],
    );
  }

  Widget _buildRealInteractiveMap(NearbyFacilitiesResult? res) {
    final markers = _buildMarkers(res);

    return ClipRRect(
      borderRadius: BorderRadius.circular(20),
      child: Container(
        height: 268,
        decoration: BoxDecoration(
          color: const Color(0xFFE5E8EB),
          borderRadius: BorderRadius.circular(20),
        ),
        child: Stack(
          children: [
            FlutterMap(
              key: _mapWidgetKey,
              mapController: _mapController,
              options: MapOptions(
                initialCenter: _mapCenter,
                initialZoom: _mapZoom,
                minZoom: 6.0,
                maxZoom: 18.5,
                onTap: (_, _) {
                  if (_selectedPin != null) {
                    setState(() => _selectedPin = null);
                  }
                },
              ),
              children: [
                if (widget.enableMapTiles)
                  TileLayer(
                    key: ValueKey('map_tiles_$_tileReloadEpoch'),
                    urlTemplate:
                        'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                    fallbackUrl:
                        'https://tile.openstreetmap.de/{z}/{x}/{y}.png',
                    userAgentPackageName: 'com.firstaid.first_aid_mobile',
                    keepBuffer: 6,
                    panBuffer: 2,
                    evictErrorTileStrategy:
                        EvictErrorTileStrategy.notVisibleRespectMargin,
                  ),
                MarkerLayer(markers: markers),
              ],
            ),

            // 좌상단 범례 + 마커 클릭 안내
            Positioned(
              left: 10,
              top: 10,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.94),
                  borderRadius: BorderRadius.circular(999),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.08),
                      blurRadius: 6,
                    ),
                  ],
                ),
                child: const Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(Icons.circle, size: 8, color: FirstAidTokens.brandBlue),
                    SizedBox(width: 4),
                    Text('현위치  ', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
                    Icon(Icons.local_hospital_rounded, size: 12, color: FirstAidTokens.emergencyRed),
                    SizedBox(width: 3),
                    Text('응급실  ', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
                    Icon(Icons.bolt_rounded, size: 12, color: FirstAidTokens.safeTeal),
                    SizedBox(width: 2),
                    Text('AED · 점 탭하여 상세보기', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
                  ],
                ),
              ),
            ),

            // 우측 줌 +/- & 중심 복귀 버튼
            Positioned(
              right: 10,
              bottom: 10,
              child: Column(
                children: [
                  _MapFloatButton(
                    icon: Icons.add_rounded,
                    tooltip: '확대',
                    onTap: () {
                      final nextZoom = (_mapController.camera.zoom + 1.0).clamp(6.0, 18.5);
                      _mapController.move(_mapController.camera.center, nextZoom);
                    },
                  ),
                  const SizedBox(height: 6),
                  _MapFloatButton(
                    icon: Icons.remove_rounded,
                    tooltip: '축소',
                    onTap: () {
                      final nextZoom = (_mapController.camera.zoom - 1.0).clamp(6.0, 18.5);
                      _mapController.move(_mapController.camera.center, nextZoom);
                    },
                  ),
                  const SizedBox(height: 6),
                  _MapFloatButton(
                    icon: Icons.center_focus_strong_rounded,
                    tooltip: '기준 위치로 이동',
                    onTap: () {
                      final lat = res?.centerLat ?? _mapCenter.latitude;
                      final lon = res?.centerLon ?? _mapCenter.longitude;
                      _safeMoveMap(LatLng(lat, lon), _showAedTab ? 16.8 : 15.2);
                    },
                  ),
                  const SizedBox(height: 6),
                  _MapFloatButton(
                    icon: Icons.refresh_rounded,
                    tooltip: '지도 다시 불러오기',
                    onTap: () => setState(() => _tileReloadEpoch += 1),
                  ),
                ],
              ),
            ),

            // 좌하단 지도 저작권 표기
            Positioned(
              left: 8,
              bottom: 6,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.78),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: const Text(
                  '© OpenStreetMap',
                  style: TextStyle(fontSize: 9, color: FirstAidTokens.textMuted),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// 지도 마커 클릭 시 표시되는 선택 지점 상세 정보 카드.
  Widget _buildSelectedPinInfoCard(_SelectedMapPin pin) {
    if (pin.isAed && pin.aed != null) {
      final a = pin.aed!;
      final dist = _formatDistance(a.distanceKm, a.distanceM);
      return Container(
        key: const ValueKey('selected_pin_card'),
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: FirstAidTokens.surfaceCard,
          borderRadius: BorderRadius.circular(20),
          boxShadow: [
            BoxShadow(
              color: FirstAidTokens.safeTeal.withValues(alpha: 0.12),
              blurRadius: 14,
              offset: const Offset(0, 4),
            ),
          ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.bolt_rounded, size: 20, color: FirstAidTokens.safeTeal),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    '선택한 AED · ${a.org}',
                    style: const TextStyle(
                      fontSize: 19.5,
                      fontWeight: FontWeight.w700,
                      color: FirstAidTokens.textPrimary,
                    ),
                  ),
                ),
                if (dist.isNotEmpty)
                  Text(
                    dist,
                    style: const TextStyle(
                      fontSize: 17.5,
                      fontWeight: FontWeight.w700,
                      color: FirstAidTokens.safeTeal,
                    ),
                  ),
                IconButton(
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                  icon: const Icon(Icons.close_rounded, size: 22),
                  onPressed: () => setState(() => _selectedPin = null),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              '설치 위치: ${a.place}',
              style: const TextStyle(
                fontSize: 17.5,
                fontWeight: FontWeight.w700,
                color: FirstAidTokens.safeTeal,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              a.address,
              style: const TextStyle(fontSize: 15.5, color: FirstAidTokens.textSecondary),
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                if (a.tel.isNotEmpty)
                  FilledButton.icon(
                    onPressed: () => launchPhoneCall(context, a.tel, label: a.org),
                    style: FilledButton.styleFrom(
                      backgroundColor: FirstAidTokens.safeTeal,
                      foregroundColor: Colors.white,
                      elevation: 0,
                      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
                      minimumSize: Size.zero,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14),
                      ),
                    ),
                    icon: const Icon(Icons.phone_rounded, size: 18),
                    label: Text(a.tel, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                  ),
                if (a.kakaoMapUrl != null)
                  _MapMiniButton(
                    label: '카카오맵 길찾기',
                    onTap: () => launchExternalMapUrl(context, a.kakaoMapUrl!),
                  ),
                if (a.naverMapUrl != null)
                  _MapMiniButton(
                    label: '네이버지도',
                    onTap: () => launchExternalMapUrl(context, a.naverMapUrl!),
                  ),
              ],
            ),
          ],
        ),
      );
    }

    final er = pin.er!;
    final dist = _formatDistance(er.distanceKm, er.distanceM);
    return Container(
      key: const ValueKey('selected_pin_card'),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: FirstAidTokens.surfaceCard,
        borderRadius: BorderRadius.circular(20),
        boxShadow: [
          BoxShadow(
            color: FirstAidTokens.emergencyRed.withValues(alpha: 0.12),
            blurRadius: 14,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.local_hospital_rounded, size: 20, color: FirstAidTokens.emergencyRed),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  er.name,
                  style: const TextStyle(
                    fontSize: 19.5,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
              ),
              if (dist.isNotEmpty)
                Text(
                  dist,
                  style: const TextStyle(
                    fontSize: 17.5,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.emergencyRed,
                  ),
                ),
              IconButton(
                visualDensity: VisualDensity.compact,
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                icon: const Icon(Icons.close_rounded, size: 22),
                onPressed: () => setState(() => _selectedPin = null),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            er.address,
            style: const TextStyle(fontSize: 15.5, color: FirstAidTokens.textSecondary),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              if (er.availableErBeds != null)
                _InfoPill(
                  text: '가용병상 ${er.availableErBeds}',
                  bg: er.availableErBeds! > 0
                      ? FirstAidTokens.safeTealSoft
                      : FirstAidTokens.emergencyRedSoft,
                  fg: er.availableErBeds! > 0
                      ? FirstAidTokens.safeTeal
                      : FirstAidTokens.emergencyRed,
                ),
              if (er.ctAvailable == 'Y')
                const _InfoPill(
                  text: 'CT 가능',
                  bg: FirstAidTokens.brandBlueSoft,
                  fg: FirstAidTokens.brandBlue,
                ),
              if (er.mriAvailable == 'Y')
                const _InfoPill(
                  text: 'MRI 가능',
                  bg: FirstAidTokens.brandBlueSoft,
                  fg: FirstAidTokens.brandBlue,
                ),
            ],
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (er.tel.isNotEmpty)
                FilledButton.icon(
                  onPressed: () => launchPhoneCall(context, er.tel, label: er.name),
                  style: FilledButton.styleFrom(
                    backgroundColor: FirstAidTokens.emergencyRed,
                    foregroundColor: Colors.white,
                    elevation: 0,
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
                    minimumSize: Size.zero,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                  ),
                  icon: const Icon(Icons.phone_rounded, size: 15),
                  label: Text(er.tel, style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700)),
                ),
              if (er.kakaoMapUrl != null)
                _MapMiniButton(
                  label: '카카오맵 길찾기',
                  onTap: () => launchExternalMapUrl(context, er.kakaoMapUrl!),
                ),
              if (er.naverMapUrl != null)
                _MapMiniButton(
                  label: '네이버지도',
                  onTap: () => launchExternalMapUrl(context, er.naverMapUrl!),
                ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildSegmentTab({
    required String label,
    required bool selected,
    required Color activeColor,
    required VoidCallback onTap,
  }) {
    return Expanded(
      child: GestureDetector(
        onTap: onTap,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 140),
          padding: const EdgeInsets.symmetric(vertical: 10),
          decoration: BoxDecoration(
            color: selected ? FirstAidTokens.surfaceCard : Colors.transparent,
            borderRadius: BorderRadius.circular(11),
            boxShadow: selected
                ? [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.05),
                      blurRadius: 6,
                      offset: const Offset(0, 2),
                    ),
                  ]
                : null,
          ),
          alignment: Alignment.center,
          child: Text(
            label,
            style: TextStyle(
              fontSize: 17,
              fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
              color: selected ? activeColor : FirstAidTokens.textSecondary,
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildErCard(
    EmergencyRoomItem item, {
    bool featured = false,
    bool selected = false,
  }) {
    final dist = _formatDistance(item.distanceKm, item.distanceM);

    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Material(
        color: selected
            ? FirstAidTokens.emergencyRedSoft
            : FirstAidTokens.surfaceCard,
        borderRadius: BorderRadius.circular(20),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => _selectErPin(item),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Flexible(
                                child: Text(
                                  item.name,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 19.5,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textPrimary,
                                    letterSpacing: -0.4,
                                  ),
                                ),
                              ),
                              if (dist.isNotEmpty) ...[
                                const SizedBox(width: 8),
                                Text(
                                  dist,
                                  style: const TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.emergencyRed,
                                  ),
                                ),
                              ],
                            ],
                          ),
                          const SizedBox(height: 5),
                          Text(
                            item.address,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 15.5,
                              color: FirstAidTokens.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (item.tel.isNotEmpty) ...[
                      const SizedBox(width: 8),
                      IconButton(
                        tooltip: '${item.name} 전화 (${item.tel})',
                        style: IconButton.styleFrom(
                          backgroundColor: FirstAidTokens.brandBlueSoft,
                          foregroundColor: FirstAidTokens.brandBlue,
                          shape: const CircleBorder(),
                        ),
                        icon: const Icon(Icons.phone_rounded, size: 19),
                        onPressed: () =>
                            launchPhoneCall(context, item.tel, label: item.name),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (item.availableErBeds != null)
                      _InfoPill(
                        text: '가용병상 ${item.availableErBeds}',
                        bg: item.availableErBeds! > 0
                            ? FirstAidTokens.safeTealSoft
                            : FirstAidTokens.emergencyRedSoft,
                        fg: item.availableErBeds! > 0
                            ? FirstAidTokens.safeTeal
                            : FirstAidTokens.emergencyRed,
                      ),
                    if (item.ctAvailable == 'Y')
                      const _InfoPill(
                        text: 'CT 가능',
                        bg: FirstAidTokens.brandBlueSoft,
                        fg: FirstAidTokens.brandBlue,
                      ),
                    if (item.mriAvailable == 'Y')
                      const _InfoPill(
                        text: 'MRI 가능',
                        bg: FirstAidTokens.brandBlueSoft,
                        fg: FirstAidTokens.brandBlue,
                      ),
                    if (item.kakaoMapUrl != null)
                      _MapMiniButton(
                        label: '카카오맵',
                        onTap: () => launchExternalMapUrl(context, item.kakaoMapUrl!),
                      ),
                    if (item.naverMapUrl != null)
                      _MapMiniButton(
                        label: '네이버지도',
                        onTap: () => launchExternalMapUrl(context, item.naverMapUrl!),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildAedCard(
    AedItem item, {
    bool featured = false,
    bool selected = false,
  }) {
    final dist = _formatDistance(item.distanceKm, item.distanceM);

    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Material(
        color: selected
            ? FirstAidTokens.safeTealSoft
            : FirstAidTokens.surfaceCard,
        borderRadius: BorderRadius.circular(20),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => _selectAedPin(item),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Flexible(
                                child: Text(
                                  item.org,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 19.5,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textPrimary,
                                    letterSpacing: -0.4,
                                  ),
                                ),
                              ),
                              if (dist.isNotEmpty) ...[
                                const SizedBox(width: 8),
                                Text(
                                  dist,
                                  style: const TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.safeTeal,
                                  ),
                                ),
                              ],
                            ],
                          ),
                          const SizedBox(height: 5),
                          Text(
                            item.place,
                            style: const TextStyle(
                              fontSize: 17,
                              fontWeight: FontWeight.w600,
                              color: FirstAidTokens.safeTeal,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            item.address,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 15,
                              color: FirstAidTokens.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    if (item.tel.isNotEmpty) ...[
                      const SizedBox(width: 8),
                      IconButton(
                        tooltip: '${item.org} 전화 (${item.tel})',
                        style: IconButton.styleFrom(
                          backgroundColor: FirstAidTokens.safeTealSoft,
                          foregroundColor: FirstAidTokens.safeTeal,
                          shape: const CircleBorder(),
                        ),
                        icon: const Icon(Icons.phone_rounded, size: 19),
                        onPressed: () =>
                            launchPhoneCall(context, item.tel, label: item.org),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  children: [
                    if (item.kakaoMapUrl != null)
                      _MapMiniButton(
                        label: '카카오맵 길찾기',
                        onTap: () => launchExternalMapUrl(context, item.kakaoMapUrl!),
                      ),
                    if (item.naverMapUrl != null)
                      _MapMiniButton(
                        label: '네이버지도',
                        onTap: () => launchExternalMapUrl(context, item.naverMapUrl!),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _MapFloatButton extends StatelessWidget {
  const _MapFloatButton({
    required this.icon,
    required this.tooltip,
    required this.onTap,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: Material(
        color: Colors.white.withValues(alpha: 0.94),
        elevation: 2,
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(7),
            child: Icon(icon, size: 17, color: FirstAidTokens.textPrimary),
          ),
        ),
      ),
    );
  }
}

class _InfoPill extends StatelessWidget {
  const _InfoPill({required this.text, required this.bg, required this.fg});

  final String text;
  final Color bg;
  final Color fg;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: fg),
      ),
    );
  }
}

class _MapMiniButton extends StatelessWidget {
  const _MapMiniButton({required this.label, required this.onTap});

  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: FirstAidTokens.surfaceSubtle,
      borderRadius: BorderRadius.circular(12),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 8),
          child: Text(
            label,
            style: const TextStyle(
              fontSize: 15.5,
              fontWeight: FontWeight.w700,
              color: FirstAidTokens.textPrimary,
            ),
          ),
        ),
      ),
    );
  }
}
