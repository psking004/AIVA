/**
 * Cloud Voice Module — POST /voice/speak (Gemini TTS).
 * Named CloudVoiceModule to avoid clashing with src/ai/voice/VoiceModule (voice pipeline).
 */

import { Module } from '@nestjs/common';
import { AuthModule } from '../auth/auth.module';
import { VoiceController } from './voice.controller';
import { VoiceService } from './voice.service';

@Module({
  imports: [AuthModule],
  controllers: [VoiceController],
  providers: [VoiceService],
  exports: [VoiceService],
})
export class CloudVoiceModule {}
