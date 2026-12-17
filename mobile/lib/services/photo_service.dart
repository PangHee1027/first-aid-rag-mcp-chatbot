import 'dart:typed_data';

import 'package:image_picker/image_picker.dart';

/// 스냅샷 사진 선택 출처 (카메라 직접 촬영 / 갤러리 앨범 선택).
enum PhotoPickSource { camera, gallery }

/// 메모리에 로드된 스냅샷 사진 바이트 + 파일명.
typedef PickedPhotoData = ({Uint8List bytes, String filename});

/// 스냅샷 사진 선택 추상 인터페이스 (테스트 주입 가능).
abstract class PhotoPickerController {
  Future<PickedPhotoData?> pickPhoto(PhotoPickSource source);
}

/// 실제 기기 카메라/갤러리(`image_picker`) 기반 스냅샷 선택 구현체.
class DevicePhotoPickerController implements PhotoPickerController {
  final ImagePicker _picker = ImagePicker();

  @override
  Future<PickedPhotoData?> pickPhoto(PhotoPickSource source) async {
    final imageSource = source == PhotoPickSource.camera
        ? ImageSource.camera
        : ImageSource.gallery;

    final XFile? picked = await _picker.pickImage(
      source: imageSource,
      maxWidth: 1280,
      maxHeight: 1280,
      imageQuality: 80,
    );
    if (picked == null) return null;

    final bytes = await picked.readAsBytes();
    if (bytes.isEmpty) return null;

    final rawName = picked.name.trim();
    final filename = rawName.isNotEmpty ? rawName : 'snapshot.jpg';
    return (bytes: bytes, filename: filename);
  }
}
